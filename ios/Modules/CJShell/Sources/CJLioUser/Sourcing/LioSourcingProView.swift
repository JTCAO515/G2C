#if os(iOS)
import PhotosUI
import SwiftUI

/// Build 111-B (`#B03 China Sourcing Pro`): Native 8-language buyer workspace with
/// four-hub floor playbooks, AES-GCM encrypted local sample CRM Vault + CSV export,
/// pure-Chinese BrightFace negotiation ShowCards, and SF International / QIMA / SGS guides.
public struct LioSourcingProView: View {
    public enum SectionTab: String, CaseIterable, Identifiable {
        case markets
        case vault
        case showCards
        case logistics

        public var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .markets:
                return language.pick(
                    en: "Markets",
                    zh: "产业带",
                    fr: "Marchés",
                    ja: "市場マップ",
                    ru: "Рынки",
                    es: "Mercados",
                    ko: "시장 지도",
                    de: "Märkte"
                )
            case .vault:
                return language.pick(
                    en: "Sample Vault",
                    zh: "样品档案",
                    fr: "Coffre",
                    ja: "サンプル帳",
                    ru: "Хранилище",
                    es: "Bóveda",
                    ko: "샘플 보관함",
                    de: "Muster-Tresor"
                )
            case .showCards:
                return language.pick(
                    en: "Trade Cards",
                    zh: "谈判卡",
                    fr: "Cartes",
                    ja: "商談カード",
                    ru: "Карточки",
                    es: "Tarjetas",
                    ko: "협상 카드",
                    de: "Karten"
                )
            case .logistics:
                return language.pick(
                    en: "Ship & QC",
                    zh: "寄样验货",
                    fr: "Envoi & QC",
                    ja: "発送・検品",
                    ru: "Отправка и QC",
                    es: "Envío y QC",
                    ko: "배송·검품",
                    de: "Versand & QC"
                )
            }
        }
    }

    let language: LioLanguage
    @State private var selectedTab: SectionTab = .markets
    @State private var selectedHub: LioSourcingHub = .guangzhou
    @State private var vault: LioSourcingVaultModel
    @State private var showingSampleEditor = false
    @State private var editingSample: LioSourcingSampleRecord?
    @State private var presentedShowCard: PresentedShowCard?
    @State private var destinationISO: String = "US"
    @State private var confirmingClearVault = false
    @State private var exportedCSVURL: URL?

    private struct PresentedShowCard: Identifiable {
        let id = UUID()
        let title: String
        let content: LioShowCardContent
        let identifierPrefix: String
    }

    public init(language: LioLanguage, vault: LioSourcingVaultModel? = nil) {
        self.language = language
        _vault = State(initialValue: vault ?? LioSourcingVaultModel())
    }

    public var body: some View {
        VStack(spacing: 0) {
            tabBar
                .padding(.horizontal, LioTheme.Spacing.md)
                .padding(.vertical, LioTheme.Spacing.xs)
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    switch selectedTab {
                    case .markets:
                        marketsSection
                    case .vault:
                        vaultSection
                    case .showCards:
                        showCardsSection
                    case .logistics:
                        logisticsSection
                    }
                    complianceFooterCard
                }
                .padding(LioTheme.Spacing.md)
            }
        }
        .background(LioTheme.paper)
        .foregroundStyle(LioTheme.ink)
        .navigationTitle(language.pick(
            en: "China Sourcing Pro",
            zh: "中国供应链买手",
            fr: "China Sourcing Pro",
            ja: "中国仕入れプロ",
            ru: "China Sourcing Pro",
            es: "China Sourcing Pro",
            ko: "중국 소싱 프로",
            de: "China Sourcing Pro"
        ))
        .navigationBarTitleDisplayMode(.inline)
        .lioHidesTabBar()
        .task {
            vault.loadIfNeeded()
        }
        .sheet(isPresented: $showingSampleEditor) {
            LioSourcingSampleEditorSheet(
                language: language,
                initialHub: selectedHub,
                existing: editingSample,
                defaultFXRate: vault.defaultFXRateCNYPerUSD,
                onSavePhoto: { try vault.savePhoto($0) },
                onSave: { record in
                    try vault.upsert(record)
                    editingSample = nil
                    showingSampleEditor = false
                }
            )
        }
        .fullScreenCover(item: $presentedShowCard) { item in
            LioShowCardSheet(
                language: language,
                content: item.content,
                title: item.title,
                identifierPrefix: item.identifierPrefix
            )
        }
        .confirmationDialog(
            language.pick(
                en: "Erase all encrypted samples?",
                zh: "清空全部加密样品档案？",
                fr: "Effacer tous les échantillons chiffrés ?",
                ja: "暗号化サンプル記録をすべて消去しますか？",
                ru: "Удалить все зашифрованные образцы?",
                es: "¿Borrar todas las muestras cifradas?",
                ko: "암호화된 샘플 기록을 모두 삭제할까요?",
                de: "Alle verschlüsselten Muster löschen?"
            ),
            isPresented: $confirmingClearVault,
            titleVisibility: .visible
        ) {
            Button(
                language.pick(
                    en: "Erase Vault",
                    zh: "彻底清空档案",
                    fr: "Effacer le coffre",
                    ja: "すべて消去",
                    ru: "Очистить хранилище",
                    es: "Borrar bóveda",
                    ko: "보관함 비우기",
                    de: "Tresor leeren"
                ),
                role: .destructive
            ) {
                try? vault.clearAll()
            }
        }
    }

    private var tabBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(SectionTab.allCases) { tab in
                    let isSelected = selectedTab == tab
                    Button {
                        selectedTab = tab
                    } label: {
                        Text(tab.title(language))
                            .font(.subheadline.weight(isSelected ? .semibold : .medium))
                            .foregroundStyle(isSelected ? LioTheme.onVermilion : LioTheme.ink)
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .padding(.vertical, LioTheme.Spacing.xs)
                            .background(
                                isSelected ? LioTheme.vermilion : LioTheme.surface,
                                in: Capsule()
                            )
                            .overlay {
                                if !isSelected {
                                    Capsule().stroke(LioTheme.hairline, lineWidth: 1)
                                }
                            }
                    }
                    .buttonStyle(.plain)
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.sourcing.tab.\(tab.rawValue)")
                }
            }
        }
    }

    // MARK: - 1. Four-Hub Playbooks

    private var marketsSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(LioSourcingHub.allCases) { hub in
                        let active = hub == selectedHub
                        Button {
                            selectedHub = hub
                        } label: {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(hub.title(language))
                                    .font(.subheadline.weight(.semibold))
                                    .foregroundStyle(active ? LioTheme.onVermilion : LioTheme.ink)
                                Text(hub.adcode)
                                    .font(.caption2)
                                    .foregroundStyle(active ? LioTheme.onVermilion.opacity(0.85) : LioTheme.inkSecondary)
                            }
                            .padding(.horizontal, LioTheme.Spacing.sm)
                            .padding(.vertical, LioTheme.Spacing.xs)
                            .background(
                                active ? LioTheme.vermilion : LioTheme.surface,
                                in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                            )
                            .overlay {
                                if !active {
                                    RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous)
                                        .stroke(LioTheme.hairline, lineWidth: 1)
                                }
                            }
                        }
                        .buttonStyle(.plain)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.sourcing.hub.\(hub.rawValue)")
                    }
                }
            }

            VStack(alignment: .leading, spacing: 4) {
                Text(selectedHub.title(language))
                    .font(LioTheme.display(.title3).weight(.bold))
                Text(selectedHub.specialty(language))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
            }

            ForEach(LioSourcingCatalog.transitCards(for: selectedHub)) { transit in
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    HStack {
                        Label(
                            language.pick(
                                en: "Transit Card",
                                zh: "涉外交通卡",
                                fr: "Carte transport",
                                ja: "交通カード",
                                ru: "Транспортная карта",
                                es: "Tarjeta de transporte",
                                ko: "교통 카드",
                                de: "Anfahrtskarte"
                            ),
                            systemImage: "tram.fill"
                        )
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.jade)
                        Spacer()
                        Button {
                            presentedShowCard = PresentedShowCard(
                                title: transit.name.text(language),
                                content: transit.driverShowCard(language: language),
                                identifierPrefix: "lio.sourcing.transit.\(transit.id)"
                            )
                        } label: {
                            Label(
                                language.pick(
                                    en: "Show Driver",
                                    zh: "给司机看",
                                    fr: "Montrer au chauffeur",
                                    ja: "運転手に見せる",
                                    ru: "Показать водителю",
                                    es: "Mostrar al conductor",
                                    ko: "기사님께 보여주기",
                                    de: "Fahrer zeigen"
                                ),
                                systemImage: "car.fill"
                            )
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.vermilion)
                        }
                        .buttonStyle(.plain)
                        .frame(minHeight: 44)
                    }
                    Text(transit.name.text(language))
                        .font(.headline)
                    Text(transit.metro.text(language))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.ink)
                    Text(transit.note.text(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            }

            ForEach(LioSourcingCatalog.markets(for: selectedHub)) { market in
                marketCard(market)
            }
        }
    }

    private func marketCard(_ market: LioSourcingMarket) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(market.name.text(language))
                        .font(.headline)
                    Text(market.nameZH)
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                Spacer(minLength: 8)
                Button {
                    presentedShowCard = PresentedShowCard(
                        title: market.name.text(language),
                        content: market.driverShowCard(language: language),
                        identifierPrefix: "lio.sourcing.market.\(market.id)"
                    )
                } label: {
                    Image(systemName: "car.circle.fill")
                        .font(.title3)
                        .foregroundStyle(LioTheme.vermilion)
                        .frame(width: 44, height: 44)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(language.pick(
                    en: "Show driver address",
                    zh: "给司机出示地址",
                    fr: "Montrer l'adresse au chauffeur",
                    ja: "運転手に住所を見せる",
                    ru: "Показать адрес водителю",
                    es: "Mostrar dirección al conductor",
                    ko: "기사님께 주소 보여주기",
                    de: "Adresse dem Fahrer zeigen"
                ))
            }

            Label(market.hours.text(language), systemImage: "clock")
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            Label(market.metro.text(language), systemImage: "tram")
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)

            Divider().overlay(LioTheme.hairline)

            ForEach(market.floors) { fl in
                HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                    Text(fl.floorLabel)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.jade)
                        .frame(width: 82, alignment: .leading)
                    Text(fl.focus.text(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            ForEach(Array(market.buyerTips.enumerated()), id: \.offset) { _, tip in
                HStack(alignment: .top, spacing: 6) {
                    Image(systemName: "lightbulb.fill")
                        .font(.caption)
                        .foregroundStyle(LioTheme.gold)
                        .padding(.top, 2)
                    Text(tip.text(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    // MARK: - 2. Encrypted On-Device Sample CRM Vault

    private var vaultSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Label(
                    language.pick(
                        en: "AES-256-GCM Encrypted On-Device Vault",
                        zh: "端侧 AES-256-GCM 加密样品档案库",
                        fr: "Coffre local chiffré AES-256-GCM",
                        ja: "端末内 AES-256-GCM 暗号化サンプル保管庫",
                        ru: "Локальное хранилище AES-256-GCM",
                        es: "Bóveda local cifrada AES-256-GCM",
                        ko: "기기 내 AES-256-GCM 암호화 샘플 보관함",
                        de: "Lokal verschlüsselter AES-256-GCM-Tresor"
                    ),
                    systemImage: "lock.shield.fill"
                )
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.jade)

                Text(language.pick(
                    en: "Excluded from iCloud backup and physically separated from chat AI & public catalogs. Log sample photos, booth numbers, WeChat cards, RMB/USD quotes, MOQ, lead times & CE/FCC/UL/RoHS.",
                    zh: "已排除 iCloud 备份，并与公共库及对话模型物理隔离。安全保存样品图引用、档口号、微信备注、人民币/美元自动换算、MOQ、交期与 CE/FCC/UL/RoHS 认证。",
                    fr: "Exclu d'iCloud et isolé de l'IA et des catalogues publics. Enregistrez photos, stands, WeChat, prix RMB/USD, MOQ, délais et certificats.",
                    ja: "iCloudバックアップ除外・AIおよび公開データと物理分離。サンプル写真参照・ブース番号・WeChatメモ・RMB/USD換算・MOQ・納期・認証を安全保存。",
                    ru: "Исключено из iCloud и изолировано от ИИ и общих баз. Храните фото образцов, павильоны, WeChat, цены RMB/USD, MOQ, сроки и сертификаты.",
                    es: "Excluido de iCloud y aislado de la IA y catálogos públicos. Guarda fotos, puesto, WeChat, precios RMB/USD, MOQ, plazos y certificaciones.",
                    ko: "iCloud 백업에서 제외되며 공개 데이터 및 AI와 물리적으로 분리됩니다. 샘플 사진·부스번호·위챗 메모·RMB/USD 환산·MOQ·납기·인증을 안전하게 저장하세요.",
                    de: "Vom iCloud-Backup ausgeschlossen und strikt von KI & öffentlichen Katalogen getrennt. Speichere Musterfotos, Standnummern, WeChat-Notizen, RMB/USD-Preise, MOQ, Lieferzeiten & Zertifikate."
                ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)

                HStack(spacing: LioTheme.Spacing.xs) {
                    Button {
                        editingSample = nil
                        showingSampleEditor = true
                    } label: {
                        Label(
                            language.pick(
                                en: "Log Sample",
                                zh: "拍样建档",
                                fr: "Ajouter",
                                ja: "サンプル追加",
                                ru: "Добавить образец",
                                es: "Añadir muestra",
                                ko: "샘플 추가",
                                de: "Muster erfassen"
                            ),
                            systemImage: "plus.circle.fill"
                        )
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.sourcing.vault.add")

                    if !vault.records.isEmpty {
                        Button {
                            exportedCSVURL = try? vault.writeTemporaryCSVFile()
                        } label: {
                            Label(
                                language.pick(
                                    en: "Prepare CSV",
                                    zh: "生成 CSV",
                                    fr: "Exporter CSV",
                                    ja: "CSV作成",
                                    ru: "Экспорт CSV",
                                    es: "Exportar CSV",
                                    ko: "CSV 생성",
                                    de: "CSV erstellen"
                                ),
                                systemImage: "tablecells"
                            )
                        }
                        .buttonStyle(LioSecondaryButtonStyle())
                        .accessibilityIdentifier("lio.sourcing.vault.export")
                    }
                }

                if let csvURL = exportedCSVURL {
                    ShareLink(
                        item: csvURL,
                        subject: Text(verbatim: "Go2China Sourcing List (UTF-8 CSV)")
                    ) {
                        Label(
                            language.pick(
                                en: "Share Excel-ready English CSV (UTF-8 BOM)",
                                zh: "一键导出 Excel 兼容英文采购清单（UTF-8 BOM）",
                                fr: "Partager le CSV Excel (UTF-8 BOM)",
                                ja: "Excel対応英語CSV（UTF-8 BOM）を共有",
                                ru: "Поделиться Excel CSV (UTF-8 BOM)",
                                es: "Compartir CSV para Excel (UTF-8 BOM)",
                                ko: "Excel 호환 영문 CSV(UTF-8 BOM) 공유",
                                de: "Excel-kompatible CSV (UTF-8 BOM) teilen"
                            ),
                            systemImage: "square.and.arrow.up"
                        )
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .frame(minHeight: 44)
                    }
                    .accessibilityIdentifier("lio.sourcing.vault.share-csv")
                }
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))

            if vault.records.isEmpty {
                Text(language.pick(
                    en: "No samples logged yet. Tap Log Sample at any market booth to save a quote and photo locally.",
                    zh: "暂未建档任何样品。逛档口时点击「拍样建档」即可本地加密保存报价与供应商备注。",
                    fr: "Aucun échantillon enregistré. Touchez Ajouter au stand pour sauvegarder prix et photo localement.",
                    ja: "サンプル記録はまだありません。市場ブースで「サンプル追加」をタップしてローカル保存できます。",
                    ru: "Образцов пока нет. Нажмите «Добавить образец» у павильона, чтобы сохранить цену и заметку локально.",
                    es: "Aún no hay muestras guardadas. Pulsa Añadir muestra en el puesto para registrar cotizaciones.",
                    ko: "아직 저장된 샘플이 없습니다. 부스에서 '샘플 추가'를 눌러 견적과 메모를 암호화 저장하세요.",
                    de: "Noch keine Muster erfasst. Tippe am Stand auf „Muster erfassen“, um Preis und Notiz lokal zu sichern."
                ))
                .font(.subheadline)
                .foregroundStyle(LioTheme.inkSecondary)
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            } else {
                ForEach(vault.records) { rec in
                    sampleRowCard(rec)
                }
                Button(role: .destructive) {
                    confirmingClearVault = true
                } label: {
                    Text(language.pick(
                        en: "Erase all vault records on this phone",
                        zh: "清除本机全部加密样品档案",
                        fr: "Effacer tout le coffre sur ce téléphone",
                        ja: "この端末のサンプル記録を全消去",
                        ru: "Удалить все записи с этого телефона",
                        es: "Borrar todos los registros en este teléfono",
                        ko: "이 기기의 모든 샘플 기록 삭제",
                        de: "Alle Tresor-Einträge auf diesem Gerät löschen"
                    ))
                    .font(.footnote.weight(.medium))
                    .frame(minHeight: 44)
                }
                .accessibilityIdentifier("lio.sourcing.vault.clear")
            }
        }
    }

    private func sampleRowCard(_ rec: LioSourcingSampleRecord) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(rec.productTitle)
                        .font(.headline)
                    Text("\(rec.hub.title(language)) · \(rec.marketName) \(rec.boothNumber)")
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                Spacer(minLength: 8)
                VStack(alignment: .trailing, spacing: 2) {
                    Text(String(format: "$%.2f", rec.unitPriceUSD))
                        .font(.headline.monospacedDigit())
                        .foregroundStyle(LioTheme.vermilion)
                    Text(String(format: "¥%.2f · %@", rec.unitPriceCNY, rec.incoterm.rawValue))
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(LioTheme.inkSecondary)
                }
            }
            HStack(spacing: LioTheme.Spacing.sm) {
                Text("MOQ \(rec.moq)")
                    .font(.caption.weight(.medium))
                Text("\(rec.leadTimeDays)d")
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                if !rec.sortedCertificationLabels.isEmpty {
                    Text(rec.sortedCertificationLabels.joined(separator: " · "))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.jade)
                }
            }
            if !rec.supplierName.isEmpty || !rec.wechatNote.isEmpty {
                Text([rec.supplierName, rec.wechatNote].filter { !$0.isEmpty }.joined(separator: " · "))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
            HStack {
                Button(language.pick(
                    en: "Edit",
                    zh: "编辑",
                    fr: "Modifier",
                    ja: "編集",
                    ru: "Изменить",
                    es: "Editar",
                    ko: "편집",
                    de: "Bearbeiten"
                )) {
                    editingSample = rec
                    showingSampleEditor = true
                }
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .frame(minHeight: 44)
                Spacer()
                Button(role: .destructive) {
                    try? vault.delete(id: rec.id)
                } label: {
                    Image(systemName: "trash")
                        .frame(width: 44, height: 44)
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    // MARK: - 3. Bilingual Trade Negotiation ShowCards

    private var showCardsSection: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(language.pick(
                en: "Tap any card to show large pure Simplified Chinese to the booth owner while keeping your language on the front.",
                zh: "点击任意卡片可全屏展示纯中文大字面给档口老板看，正面保留买手母语核对。",
                fr: "Touchez une carte pour afficher du chinois simplifié en grand format au vendeur tout en gardant votre langue.",
                ja: "カードをタップすると店頭向けに大きな中国語画面を表示し、表面では自分の言語で確認できます。",
                ru: "Нажмите на карточку, чтобы показать крупный китайский текст продавцу, сохранив перевод для себя.",
                es: "Toca cualquier tarjeta para mostrar chino simplificado en grande al proveedor y mantener tu idioma.",
                ko: "카드를 탭하면 점주에게는 큰 중국어 화면을, 앞면에서는 내 언어로 내용을 확인할 수 있습니다.",
                de: "Tippe auf eine Karte, um dem Standbetreiber großes vereinfachtes Chinesisch zu zeigen und deine Sprache zu behalten."
            ))
            .font(.subheadline)
            .foregroundStyle(LioTheme.inkSecondary)

            ForEach(LioSourcingShowCardKind.allCases) { kind in
                Button {
                    presentedShowCard = PresentedShowCard(
                        title: kind.title(language),
                        content: kind.showCard(language: language),
                        identifierPrefix: "lio.sourcing.showcard.\(kind.rawValue)"
                    )
                } label: {
                    HStack(spacing: LioTheme.Spacing.sm) {
                        Image(systemName: kind.symbol)
                            .font(.title3)
                            .foregroundStyle(LioTheme.vermilion)
                            .frame(width: 32)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(kind.title(language))
                                .font(.headline)
                                .foregroundStyle(LioTheme.ink)
                            Text(kind.subtitle(language))
                                .font(.footnote)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Spacer(minLength: 8)
                        Image(systemName: "chevron.forward")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                    }
                    .padding(LioTheme.Spacing.md)
                    .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.sourcing.card.\(kind.rawValue)")
            }
        }
    }

    // MARK: - 4. SF International Sample Shipping & Licensed QC / Freight Directory

    private var logisticsSection: some View {
        let range = LioSourcingCatalog.transitDaysRange(forISOCountry: destinationISO)
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Label(
                    language.pick(
                        en: "SF International Sample Export Bridge",
                        zh: "顺丰国际样品寄回国指引",
                        fr: "Expédition d'échantillons SF International",
                        ja: "順豊国際（SF）サンプル発送ガイド",
                        ru: "Отправка образцов SF International",
                        es: "Envío internacional de muestras SF Express",
                        ko: "순펑 국제(SF) 샘플 발송 가이드",
                        de: "SF International Musterversand-Guide"
                    ),
                    systemImage: "airplane.departure"
                )
                .font(.headline)
                .foregroundStyle(LioTheme.ink)

                Text(LioSourcingCatalog.sfSampleGuideSummary.text(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)

                HStack {
                    Text(language.pick(
                        en: "Destination",
                        zh: "目的国家/地区",
                        fr: "Destination",
                        ja: "発送先",
                        ru: "Направление",
                        es: "Destino",
                        ko: "목적지",
                        de: "Zielland"
                    ))
                    .font(.subheadline)
                    Spacer()
                    Picker("Destination", selection: $destinationISO) {
                        ForEach(["US", "GB", "DE", "FR", "AU", "CA", "JP", "KR", "SG", "HK"], id: \.self) { code in
                            Text(code).tag(code)
                        }
                    }
                }
                .frame(minHeight: 44)

                Text(language.pick(
                    en: "Estimated SF International transit to \(destinationISO): \(range.min)–\(range.max) business days (subject to customs clearance).",
                    zh: "顺丰国际寄往 \(destinationISO) 参考时效：\(range.min)–\(range.max) 个工作日（以海关清关为准）。",
                    fr: "Délai indicatif SF International vers \(destinationISO) : \(range.min)–\(range.max) jours ouvrés (hors douane).",
                    ja: "\(destinationISO) 向け順豊国際便の目安：\(range.min)〜\(range.max) 営業日（通関状況により変動）。",
                    ru: "Ориентировочный срок SF International в \(destinationISO): \(range.min)–\(range.max) рабочих дней.",
                    es: "Tránsito estimado SF International a \(destinationISO): \(range.min)–\(range.max) días hábiles (según aduana).",
                    ko: "\(destinationISO)행 순펑 국제 예상 소요일: \(range.min)–\(range.max) 영업일(통관 기준).",
                    de: "Geschätzte SF-International-Laufzeit nach \(destinationISO): \(range.min)–\(range.max) Werktage (zollabhängig)."
                ))
                .font(.footnote.weight(.medium))
                .foregroundStyle(LioTheme.jade)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))

            Text(language.pick(
                en: "Licensed Third-Party QC & Freight Partners",
                zh: "持牌第三方验货与合规跨境货代",
                fr: "Partenaires QC et fret agréés",
                ja: "認可第三者検品・国際貨物パートナー",
                ru: "Лицензированные партнёры QC и логистики",
                es: "Socios autorizados de QC y carga",
                ko: "인가 제3자 검품 및 국제 화물 파트너",
                de: "Lizenzierte QC- & Frachtpartner"
            ))
            .font(.headline)

            ForEach(LioSourcingCatalog.partners) { partner in
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    HStack {
                        Label(partner.name, systemImage: partner.symbol)
                            .font(.headline)
                        Spacer()
                        Text(partner.categoryBadge.text(language))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.jade)
                    }
                    Text(partner.summary.text(language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                    Link(destination: partner.officialURL) {
                        Label(
                            language.pick(
                                en: "Open official site",
                                zh: "访问官方站点",
                                fr: "Ouvrir le site officiel",
                                ja: "公式サイトを開く",
                                ru: "Открыть официальный сайт",
                                es: "Abrir sitio oficial",
                                ko: "공식 사이트 열기",
                                de: "Offizielle Website öffnen"
                            ),
                            systemImage: "arrow.up.right.square"
                        )
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .frame(minHeight: 44)
                    }
                }
                .padding(LioTheme.Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            }
        }
    }

    private var complianceFooterCard: some View {
        VStack(alignment: .leading, spacing: 4) {
            Label(
                language.pick(
                    en: "Compliance & Independence Notice",
                    zh: "合规与独立边界声明",
                    fr: "Conformité et indépendance",
                    ja: "コンプライアンスと独立性の明示",
                    ru: "Соответствие и независимость",
                    es: "Cumplimiento e independencia",
                    ko: "규정 준수 및 독립성 안내",
                    de: "Compliance- & Unabhängigkeitshinweis"
                ),
                systemImage: "info.circle"
            )
            .font(.caption.weight(.semibold))
            .foregroundStyle(LioTheme.ink)
            Text(LioSourcingCatalog.adr0010BoundaryNote.text(language))
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}

private struct LioSourcingSampleEditorSheet: View {
    let language: LioLanguage
    let existing: LioSourcingSampleRecord?
    let onSavePhoto: (Data) throws -> String
    let onSave: (LioSourcingSampleRecord) throws -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var hub: LioSourcingHub
    @State private var marketName: String
    @State private var boothNumber: String
    @State private var productTitle: String
    @State private var supplierName: String
    @State private var wechatNote: String
    @State private var unitPriceCNYText: String
    @State private var fxRateText: String
    @State private var moqText: String
    @State private var leadTimeText: String
    @State private var incoterm: LioSourcingIncoterm
    @State private var certifications: Set<LioSourcingCertification>
    @State private var notes: String
    @State private var photoReferenceID: String?
    @State private var selectedPhotoItem: PhotosPickerItem?
    @State private var errorNotice: String?

    init(
        language: LioLanguage,
        initialHub: LioSourcingHub,
        existing: LioSourcingSampleRecord?,
        defaultFXRate: Double,
        onSavePhoto: @escaping (Data) throws -> String,
        onSave: @escaping (LioSourcingSampleRecord) throws -> Void
    ) {
        self.language = language
        self.existing = existing
        self.onSavePhoto = onSavePhoto
        self.onSave = onSave
        _hub = State(initialValue: existing?.hub ?? initialHub)
        _marketName = State(initialValue: existing?.marketName ?? "")
        _boothNumber = State(initialValue: existing?.boothNumber ?? "")
        _productTitle = State(initialValue: existing?.productTitle ?? "")
        _supplierName = State(initialValue: existing?.supplierName ?? "")
        _wechatNote = State(initialValue: existing?.wechatNote ?? "")
        _unitPriceCNYText = State(initialValue: existing.map { String(format: "%.2f", $0.unitPriceCNY) } ?? "")
        _fxRateText = State(initialValue: String(format: "%.2f", existing?.fxRateCNYPerUSD ?? defaultFXRate))
        _moqText = State(initialValue: existing.map { String($0.moq) } ?? "100")
        _leadTimeText = State(initialValue: existing.map { String($0.leadTimeDays) } ?? "15")
        _incoterm = State(initialValue: existing?.incoterm ?? .exw)
        _certifications = State(initialValue: existing?.certifications ?? [])
        _notes = State(initialValue: existing?.notes ?? "")
        _photoReferenceID = State(initialValue: existing?.photoReferenceID)
    }

    private var previewUSD: Double {
        let cny = Double(unitPriceCNYText.trimmingCharacters(in: .whitespaces)) ?? 0
        let fx = Double(fxRateText.trimmingCharacters(in: .whitespaces)) ?? LioSourcingSampleRecord.defaultFXRateCNYPerUSD
        guard fx > 0 else { return 0 }
        return (cny / fx * 100).rounded() / 100.0
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                    Picker(language.pick(
                        en: "Hub",
                        zh: "产业带",
                        fr: "Pôle",
                        ja: "エリア",
                        ru: "Кластер",
                        es: "Centro",
                        ko: "허브",
                        de: "Zentrum"
                    ), selection: $hub) {
                        ForEach(LioSourcingHub.allCases) { item in
                            Text(item.title(language)).tag(item)
                        }
                    }
                    .pickerStyle(.segmented)

                    field(language.pick(
                        en: "Product name *",
                        zh: "样品名称 *",
                        fr: "Nom du produit *",
                        ja: "サンプル名 *",
                        ru: "Название товара *",
                        es: "Nombre del producto *",
                        ko: "샘플명 *",
                        de: "Produktname *"
                    ), text: $productTitle)

                    field(language.pick(
                        en: "Market name",
                        zh: "市场名称",
                        fr: "Marché",
                        ja: "市場名",
                        ru: "Рынок",
                        es: "Mercado",
                        ko: "시장명",
                        de: "Marktname"
                    ), text: $marketName)

                    field(language.pick(
                        en: "Booth / stall number",
                        zh: "档口号（如 1区2楼B街1234）",
                        fr: "Numéro de stand",
                        ja: "ブース番号",
                        ru: "Номер павильона",
                        es: "Número de puesto",
                        ko: "부스 번호",
                        de: "Standnummer"
                    ), text: $boothNumber)

                    field(language.pick(
                        en: "Supplier / factory name",
                        zh: "供应商 / 工厂名称",
                        fr: "Fournisseur / usine",
                        ja: "サプライヤー・工場名",
                        ru: "Поставщик / фабрика",
                        es: "Proveedor / fábrica",
                        ko: "공급업체 / 공장명",
                        de: "Lieferant / Fabrik"
                    ), text: $supplierName)

                    field(language.pick(
                        en: "WeChat ID / business card note",
                        zh: "微信号 / 名片备注",
                        fr: "WeChat / note carte de visite",
                        ja: "WeChat ID・名刺メモ",
                        ru: "WeChat / заметка с визитки",
                        es: "WeChat / nota de tarjeta",
                        ko: "위챗 ID / 명함 메모",
                        de: "WeChat-ID / Visitenkartennotiz"
                    ), text: $wechatNote)

                    HStack(spacing: LioTheme.Spacing.sm) {
                        field(language.pick(
                            en: "Unit price (CNY)",
                            zh: "单价（人民币 ¥）",
                            fr: "Prix unitaire (CNY)",
                            ja: "単価（人民元）",
                            ru: "Цена (CNY)",
                            es: "Precio unitario (CNY)",
                            ko: "단가(위안 ¥)",
                            de: "Stückpreis (CNY)"
                        ), text: $unitPriceCNYText, keyboard: .decimalPad)

                        field(language.pick(
                            en: "FX (CNY/USD)",
                            zh: "汇率（CNY/USD）",
                            fr: "Taux (CNY/USD)",
                            ja: "為替(CNY/USD)",
                            ru: "Курс (CNY/USD)",
                            es: "Tipo (CNY/USD)",
                            ko: "환율(CNY/USD)",
                            de: "Kurs (CNY/USD)"
                        ), text: $fxRateText, keyboard: .decimalPad)
                    }

                    Text(String(format: "≈ $%.2f USD", previewUSD))
                        .font(.subheadline.weight(.semibold).monospacedDigit())
                        .foregroundStyle(LioTheme.jade)

                    HStack(spacing: LioTheme.Spacing.sm) {
                        field("MOQ", text: $moqText, keyboard: .numberPad)
                        field(language.pick(
                            en: "Lead time (days)",
                            zh: "交期（天）",
                            fr: "Délai (jours)",
                            ja: "納期（日）",
                            ru: "Срок (дней)",
                            es: "Plazo (días)",
                            ko: "납기(일)",
                            de: "Lieferzeit (Tage)"
                        ), text: $leadTimeText, keyboard: .numberPad)
                    }

                    Picker("Incoterm", selection: $incoterm) {
                        ForEach(LioSourcingIncoterm.allCases) { term in
                            Text(term.rawValue).tag(term)
                        }
                    }
                    .pickerStyle(.segmented)

                    VStack(alignment: .leading, spacing: 6) {
                        Text(language.pick(
                            en: "Certifications",
                            zh: "合规认证",
                            fr: "Certifications",
                            ja: "認証",
                            ru: "Сертификаты",
                            es: "Certificaciones",
                            ko: "인증",
                            de: "Zertifikate"
                        ))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)

                        HStack(spacing: LioTheme.Spacing.xs) {
                            ForEach(LioSourcingCertification.allCases) { cert in
                                let on = certifications.contains(cert)
                                Button {
                                    if on { certifications.remove(cert) }
                                    else { certifications.insert(cert) }
                                } label: {
                                    Text(cert.badgeLabel)
                                        .font(.caption.weight(.semibold))
                                        .foregroundStyle(on ? LioTheme.onVermilion : LioTheme.ink)
                                        .padding(.horizontal, 10)
                                        .padding(.vertical, 6)
                                        .background(on ? LioTheme.vermilion : LioTheme.surface, in: Capsule())
                                        .overlay {
                                            if !on { Capsule().stroke(LioTheme.hairline, lineWidth: 1) }
                                        }
                                }
                                .buttonStyle(.plain)
                                .frame(minHeight: 44)
                            }
                        }
                    }

                    let photoButtonLabel = photoReferenceID == nil
                        ? language.pick(
                            en: "Attach local sample photo (device only)",
                            zh: "附加本地样品图（仅存本机加密区）",
                            fr: "Joindre une photo locale (appareil uniquement)",
                            ja: "サンプル写真を端末内に添付",
                            ru: "Прикрепить фото локально (только на устройстве)",
                            es: "Adjuntar foto local (solo en dispositivo)",
                            ko: "샘플 사진 첨부 (기기 내 전용)",
                            de: "Lokales Musterfoto anhängen (nur auf dem Gerät)"
                        )
                        : language.pick(
                            en: "Sample photo linked locally",
                            zh: "已关联本机样品图",
                            fr: "Photo locale associée",
                            ja: "サンプル写真を添付済み",
                            ru: "Фото сохранено локально",
                            es: "Foto local vinculada",
                            ko: "로컬 샘플 사진 연결됨",
                            de: "Musterfoto lokal verknüpft"
                        )
                    PhotosPicker(selection: $selectedPhotoItem, matching: .images) {
                        Label(photoButtonLabel, systemImage: "camera.fill")
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(LioTheme.vermilion)
                        .frame(minHeight: 44)
                    }
                    .onChange(of: selectedPhotoItem) { _, newItem in
                        guard let newItem else { return }
                        Task {
                            if let data = try? await newItem.loadTransferable(type: Data.self),
                               let ref = try? onSavePhoto(data) {
                                photoReferenceID = ref
                            }
                        }
                    }

                    field(language.pick(
                        en: "Notes (materials, packing, CBM)",
                        zh: "备注（材质、包装、体积 CBM）",
                        fr: "Notes (matériaux, colisage, CBM)",
                        ja: "メモ（素材・梱包・CBM）",
                        ru: "Заметки (материалы, упаковка, CBM)",
                        es: "Notas (materiales, embalaje, CBM)",
                        ko: "메모 (소재·포장·CBM)",
                        de: "Notizen (Material, Verpackung, CBM)"
                    ), text: $notes)

                    if let errorNotice {
                        Text(errorNotice)
                            .font(.footnote)
                            .foregroundStyle(LioTheme.vermilion)
                    }
                }
                .padding(LioTheme.Spacing.md)
            }
            .background(LioTheme.paper)
            .navigationTitle(language.pick(
                en: "Sample Record",
                zh: "样品建档",
                fr: "Fiche échantillon",
                ja: "サンプル記録",
                ru: "Карточка образца",
                es: "Ficha de muestra",
                ko: "샘플 기록",
                de: "Mustereintrag"
            ))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioLocalizer.foundation.string(.commonCancel, for: language)) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(language.pick(
                        en: "Save",
                        zh: "保存",
                        fr: "Enregistrer",
                        ja: "保存",
                        ru: "Сохранить",
                        es: "Guardar",
                        ko: "저장",
                        de: "Sichern"
                    )) {
                        saveRecord()
                    }
                    .disabled(productTitle.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
        }
    }

    private func saveRecord() {
        let cny = Double(unitPriceCNYText.trimmingCharacters(in: .whitespaces)) ?? 0
        let fx = Double(fxRateText.trimmingCharacters(in: .whitespaces)) ?? LioSourcingSampleRecord.defaultFXRateCNYPerUSD
        let moq = Int(moqText.trimmingCharacters(in: .whitespaces)) ?? 0
        let days = Int(leadTimeText.trimmingCharacters(in: .whitespaces)) ?? 0
        let record = LioSourcingSampleRecord(
            id: existing?.id ?? UUID(),
            createdAt: existing?.createdAt ?? Date(),
            updatedAt: Date(),
            hub: hub,
            marketName: marketName.trimmingCharacters(in: .whitespacesAndNewlines),
            boothNumber: boothNumber.trimmingCharacters(in: .whitespacesAndNewlines),
            productTitle: productTitle.trimmingCharacters(in: .whitespacesAndNewlines),
            supplierName: supplierName.trimmingCharacters(in: .whitespacesAndNewlines),
            wechatNote: wechatNote.trimmingCharacters(in: .whitespacesAndNewlines),
            photoReferenceID: photoReferenceID,
            unitPriceCNY: cny,
            fxRateCNYPerUSD: fx,
            moq: moq,
            leadTimeDays: days,
            incoterm: incoterm,
            certifications: certifications,
            notes: notes.trimmingCharacters(in: .whitespacesAndNewlines)
        )
        do {
            try onSave(record)
        } catch {
            errorNotice = language.pick(
                en: "Check numeric values and field lengths before saving.",
                zh: "请检查价格、汇率、起订量及字数限制后再保存。",
                fr: "Vérifiez les montants et longueurs avant d'enregistrer.",
                ja: "金額・為替・数量および文字数を確認して保存してください。",
                ru: "Проверьте числовые значения и длину полей перед сохранением.",
                es: "Revisa los valores numéricos y la longitud de los campos.",
                ko: "금액·환율·수량 및 글자 수 제한을 확인한 뒤 저장하세요.",
                de: "Prüfe Zahlenwerte und Feldlängen vor dem Sichern."
            )
        }
    }

    private func field(_ label: String, text: Binding<String>, keyboard: UIKeyboardType = .default) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label)
                .font(.caption)
                .foregroundStyle(LioTheme.inkSecondary)
            TextField(label, text: text)
                .keyboardType(keyboard)
                .textFieldStyle(.plain)
                .padding(.horizontal, LioTheme.Spacing.sm)
                .frame(minHeight: 44)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
        }
    }
}
#endif
