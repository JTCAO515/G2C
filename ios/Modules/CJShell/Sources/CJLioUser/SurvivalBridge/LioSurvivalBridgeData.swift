import Foundation

/// Full 8-language copy catalog for Build 113-D (Super-App Survival Bridge, AI Lens Trio & Expense Pack).
/// Zero binary `.text(en, zh)` fallbacks; Spanish uses informal `tú`; French uses consistent `tu`;
/// Russian uses CLDR plural forms.
public enum LioSurvivalBridgeCopy {
    public static let otcNonClinicalWarningZH = "仅包装物理标识识别，如需了解药物成分、适应症或用法用量，请将本药盒直接出示给执业药师或拨打 120"
    public static let otcPharmacistCardZH = "您好，请问这种药的成分、适用人群和注意事项是什么？谢谢！"

    public static func hubTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "China Survival Bridge",
            zh: "中国实操生存桥",
            fr: "Pont pratique Chine",
            ja: "中国実践サバイバル橋",
            ru: "Практический мост по Китаю",
            es: "Puente práctico en China",
            ko: "중국 실전 서바이벌 브리지",
            de: "China-Praxisbrücke"
        )
    }

    public static func defaultTripTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "China Business Trip",
            zh: "中国商务出差",
            fr: "Voyage d’affaires en Chine",
            ja: "中国出張",
            ru: "Командировка в Китай",
            es: "Viaje de negocios a China",
            ko: "중국 출장",
            de: "Geschäftsreise China"
        )
    }

    public static func tabTableQR(_ l: LioLanguage) -> String {
        l.pick(
            en: "Table QR & Allergy",
            zh: "桌码与过敏卡",
            fr: "QR Table & Allergies",
            ja: "卓QR・アレルギー",
            ru: "QR-меню и аллергии",
            es: "QR mesa y alergias",
            ko: "테이블QR·알레르기",
            de: "Tisch-QR & Allergie"
        )
    }

    public static func tabLensTrio(_ l: LioLanguage) -> String {
        l.pick(
            en: "AI Lens Trio",
            zh: "AI 镜头三合体",
            fr: "Trio Lentille IA",
            ja: "AIレンズ3種",
            ru: "ИИ-линза 3-в-1",
            es: "Trío Lente IA",
            ko: "AI 렌즈 3종",
            de: "KI-Linse 3-in-1"
        )
    }

    public static func tabExpensePack(_ l: LioLanguage) -> String {
        l.pick(
            en: "Expense Pack",
            zh: "英文报销单",
            fr: "Pack frais",
            ja: "英語精算パック",
            ru: "Отчёт расходов",
            es: "Pack gastos",
            ko: "영문 정산팩",
            de: "Spesenpaket"
        )
    }

    public static func crossContaminationDisclaimer(_ l: LioLanguage) -> String {
        l.pick(
            en: "Cross-contamination notice: Kitchens may share woks, frying oil, boards, sauces, or stocks. This card and label scan cannot guarantee zero traces. Confirm directly with staff, carry prescribed emergency medicine, and dial 120 in an emergency.",
            zh: "交叉污染风险声明：后厨可能共用炒锅、油锅、砧板、酱汁或高汤，本卡片与配料识别无法保证 100% 无致敏成分残留。重度过敏请务必当面向店员确认并随身携带急救药物，紧急情况请立即拨打 120。",
            fr: "Avis de contamination croisée : les cuisines peuvent partager woks, huile, planches, sauces ou bouillons. Cette carte et cette analyse ne garantissent pas l’absence totale de traces. Confirme avec le personnel et appelle le 120 en cas d’urgence.",
            ja: "交差汚染に関する注意：厨房では鍋・油・まな板・調味料・だしを共用している場合があり、本カードや解析で微量混入ゼロを保証できません。必ず店員へ直接確認し、緊急時は 120 に連絡してください。",
            ru: "Предупреждение о перекрёстном загрязнении: на кухне могут использоваться общие воки, масло, доски, соусы и бульоны. Карточка и сканер не гарантируют полное отсутствие следов. Уточни у персонала и при экстренной ситуации звони 120.",
            es: "Aviso de contaminación cruzada: las cocinas pueden compartir woks, aceite, tablas, salsas o caldos. Esta tarjeta y el escáner no garantizan ausencia total de trazas. Confirma con el personal y llama al 120 en una emergencia.",
            ko: "교차 오염 안내: 주방에서 웍·식용유·도마·소스·육수를 공용할 수 있어 본 카드와 분석만으로 알레르기 성분 완전 배제를 보장할 수 없습니다. 반드시 직원에게 직접 확인하고 응급 시 120에 전화하세요.",
            de: "Hinweis zur Kreuzkontamination: Küchen können Woks, Öl, Schneidebretter, Soßen oder Brühen gemeinsam nutzen. Diese Karte und die Prüfung garantieren keine völlige Allergenfreiheit. Frage direkt beim Personal nach und wähle im Notfall 120."
        )
    }

    public static func otcNonClinicalWarning(_ l: LioLanguage) -> String {
        l.pick(
            en: "Physical packaging marks only — no unverified drug or ingredient translation. To learn ingredients, indications, or dosage, show this box directly to a licensed pharmacist or dial 120.",
            zh: otcNonClinicalWarningZH,
            fr: "Marquages physiques uniquement — aucune traduction non vérifiée de médicament ou d’ingrédient. Pour connaître la composition, les indications ou la posologie, montre cette boîte à un pharmacien agréé ou appelle le 120.",
            ja: "外箱の物理表示のみ認識します（未審定の薬品名・成分翻訳は行いません）。成分・効能・用法用量はこの箱を薬剤師へ直接提示するか 120 へご連絡ください。",
            ru: "Распознаются только физические маркировки упаковки — без непроверенного перевода лекарств и состава. Чтобы узнать состав, показания или дозировку, покажи коробку лицензированному фармацевту или звони 120.",
            es: "Solo marcas físicas del envase — sin traducción no verificada de medicamentos ni ingredientes. Para conocer ingredientes, indicaciones o dosis, muestra esta caja a un farmacéutico autorizado o llama al 120.",
            ko: "포장 물리 표시만 인식하며 미검증 약품명·성분 번역은 제공하지 않습니다. 성분·효능·복용법은 이 약 상자를 면허 약사에게 직접 보여주고 확인하거나 응급 시 120에 전화하세요.",
            de: "Nur Erkennung physischer Packungsmerkmale — keine ungeprüfte Übersetzung von Wirkstoffen oder Medikamenten. Für Inhaltsstoffe, Anwendungsgebiete oder Dosierung zeige diese Packung einer Apotheke oder wähle 120."
        )
    }

    public static func showPharmacistCardButton(_ l: LioLanguage) -> String {
        l.pick(
            en: "Show Chinese Card to Pharmacist",
            zh: "向执业药师出示中文大字卡",
            fr: "Montrer la carte chinoise au pharmacien",
            ja: "薬剤師へ中国語大文字カードを提示",
            ru: "Показать фармацевту карточку на китайском",
            es: "Mostrar tarjeta en chino al farmacéutico",
            ko: "약사에게 중국어 큰 글씨 카드 보여주기",
            de: "Chinesische Karte in der Apotheke zeigen"
        )
    }

    public static func tradeAnchorDisclaimer(_ l: LioLanguage) -> String {
        l.pick(
            en: "Reference bands cover legitimate specialties and compliant trade only. Go2China strictly bans counterfeit goods, replica markets, and shopping commissions or kickbacks; always ask for a formal merchant invoice.",
            zh: "参考价格区间仅供正规特产与合规商贸议价参考；Go2China 严禁假货、高仿、侵权商品及任何导购返佣或回扣，请向正规商户索取正规凭证或发票。",
            fr: "Les fourchettes concernent uniquement les spécialités locales et le commerce légal. Go2China interdit toute contrefaçon et toute commission ou rétrocommission ; demande une facture officielle.",
            ja: "参考価格帯は正規特産品・合法商取引のみ対象です。Go2Chinaは偽造品・コピー品および案内リベート・紹介料を厳禁します。正規の領収書や発票を受け取ってください。",
            ru: "Ориентиры цен действуют только для легальных товаров. Go2China строго запрещает подделки, комиссии и откаты; всегда проси официальный чек.",
            es: "Los rangos aplican solo a especialidades legítimas y comercio legal. Go2China prohíbe falsificaciones y comisiones ocultas; pide siempre factura oficial.",
            ko: "참고 가격대는 정품 특산품 및 합법적 상거래 전용입니다. Go2China는 모조품·위조품과 쇼핑 리베이트·수수료를 엄격히 금지하며 정식 영수증 발급을 권장합니다.",
            de: "Preisspannen gelten nur für legale Spezialitäten und regulären Handel. Go2China verbietet Fälschungen sowie Provisionen oder Kickbacks strikt; verlange stets einen offiziellen Beleg."
        )
    }

    public static func expensePackTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Business Expense Pack (Concur / Expensify)",
            zh: "英文商旅报销单（Concur / Expensify）",
            fr: "Pack notes de frais (Concur / Expensify)",
            ja: "英語出張精算パック（Concur / Expensify）",
            ru: "Отчёт для командировки (Concur / Expensify)",
            es: "Pack de gastos de viaje (Concur / Expensify)",
            ko: "영문 출장 경비 정산팩 (Concur / Expensify)",
            de: "Geschäftsreise-Spesenpaket (Concur / Expensify)"
        )
    }

    public static func expensePackNonTaxBanner(_ l: LioLanguage) -> String {
        l.pick(
            en: "Non-Tax-Invoice Summary · Supports Digital E-Fapiao / General Fapiao tags, FX notes & 3% card fee calc. Exports to protected temporary files cleaned automatically on exit. Zero ID, passport, bank card, phone, email, or WeChat ID.",
            zh: "非税务报销凭证摘要 · 支持数电票/普通发票类别标注、参考汇率备注与外卡 3% 手续费计算。导出文件受端侧加密保护并在退出时自动清理，严禁写入身份证、护照、银行卡、手机号、邮箱或微信号。",
            fr: "Résumé hors facture fiscale · Gère e-fapiao / facture TVA, taux de change et frais carte 3 %. Export vers fichier temporaire protégé effacé à la sortie. Zéro passeport, pièce d’identité, carte bancaire ou téléphone.",
            ja: "非税務サマリー · 数電票／普通発票区分・参考為替・3%外貨カード手数料に対応。保護された一時ファイルへ出力し終了時に自動消去。身分証・パスポート・カード・電話・メールは一切記録しません。",
            ru: "Не налоговый счёт · Поддержка e-fapiao / обычного счёта, курса валют и комиссии 3 %. Защищённый временный файл удаляется при выходе. Без паспорта, ID, карт, телефона и email.",
            es: "Resumen sin validez fiscal · Etiquetas e-fapiao / factura IVA, tipo de cambio y comisión 3 %. Exportación en archivo temporal protegido borrado al salir. Cero pasaporte, DNI, tarjetas ni teléfono.",
            ko: "비세무 정산 요약 · 전자 영수증(수뎬퍄오)/일반 영수증 구분, 참고 환율 및 3% 수수료 지원. 보호된 임시 파일은 종료 시 자동 삭제되며 신분증·여권·카드·연락처를 저장하지 않습니다.",
            de: "Kein Steuerbeleg · Unterstützt E-Fapiao-/Fapiao-Kategorien, Referenzkurs und 3-%-Gebühr. Geschützte Temporärdatei wird beim Verlassen gelöscht. Keine Ausweis-, Pass-, Karten- oder Kontaktdaten."
        )
    }

    public static func expensePackFailClosedBanner(_ l: LioLanguage) -> String {
        l.pick(
            en: "In-app pack export is currently off in this build (fail-closed). You can still build and inspect an in-memory sanitized Concur / Expensify preview below; file export and sharing stay locked.",
            zh: "本版本付费报销单导出开关默认关闭（fail-closed）。你仍可在下方本地预览脱敏后的 Concur / Expensify 报销单，但不会写入导出文件或开放分享。",
            fr: "L’export du pack intégré est désactivé dans cette version. Tu peux voir un aperçu local sans données sensibles ci-dessous, sans écriture ni partage de fichier.",
            ja: "このビルドではアプリ内出力スイッチがオフです。下で個人情報を除いたローカルプレビューのみ確認でき、ファイル書き出しと共有はロックされています。",
            ru: "Экспорт пакета в этой сборке отключён по умолчанию. Ниже доступен только локальный предпросмотр без записи файлов и отправки.",
            es: "La exportación del pack está desactivada en esta versión. Puedes ver la vista previa local abajo sin guardar ni compartir archivos.",
            ko: "이 빌드에서는 앱 내 정산팩 내보내기가 기본 비활성화되어 있습니다. 아래에서 로컬 미리보기만 볼 수 있으며 파일 저장과 공유는 잠겨 있습니다.",
            de: "Der In-App-Export dieses Pakets ist in diesem Build deaktiviert. Unten ist nur eine bereinigte lokale Vorschau ohne Dateiausgabe oder Teilen möglich."
        )
    }

    public static func piiBlockedNotice(_ l: LioLanguage) -> String {
        l.pick(
            en: "Blocked: remove any ID card, passport, bank card, CVV, phone, email, WeChat ID, or hotel room number first.",
            zh: "已拦截：请先移除身份证号、护照号、银行卡号、安全码、手机号、邮箱、微信号或酒店房号。",
            fr: "Bloqué : supprime d’abord tout numéro de passeport, pièce d’identité, carte bancaire, CVV, téléphone, e-mail, WeChat ou chambre.",
            ja: "ブロック：身分証・パスポート・銀行カード・CVV・電話・メール・WeChat ID・部屋番号を削除してください。",
            ru: "Заблокировано: сначала удали паспорт, ID, банковскую карту, CVV, телефон, email, WeChat ID или номер комнаты.",
            es: "Bloqueado: elimina primero cualquier pasaporte, DNI, tarjeta bancaria, CVV, teléfono, correo, WeChat ID o habitación.",
            ko: "차단됨: 신분증·여권·은행카드·CVV·전화번호·이메일·위챗 ID 또는 객실 번호를 먼저 삭제하세요.",
            de: "Blockiert: Entferne zuerst Ausweis-, Pass-, Bankkarten-, CVV-, Telefon-, E-Mail-, WeChat- oder Zimmerdaten."
        )
    }

    public static func counterfeitBlockedNotice(_ l: LioLanguage) -> String {
        l.pick(
            en: "Blocked: Go2China only supports legitimate goods and never provides counterfeit, replica, or fake-market pricing.",
            zh: "已拦截：Go2China 仅支持正规合规特产与商贸品，绝不提供任何高仿、复刻、假货或仿品市场议价参考。",
            fr: "Bloqué : Go2China prend uniquement en charge les articles authentiques et refuse toute contrefaçon ou marché de copies.",
            ja: "ブロック：Go2Chinaは正規品のみ対象とし、偽造品・コピー品や模倣品市場の価格案内は一切行いません。",
            ru: "Заблокировано: Go2China поддерживает только легальные товары и не предоставляет цены на подделки или рынки реплик.",
            es: "Bloqueado: Go2China solo admite artículos legítimos y nunca ofrece precios de falsificaciones o mercados de réplicas.",
            ko: "차단됨: Go2China는 정품 거래만 지원하며 모조품·복제품·짝퉁 시장 가격 안내는 제공하지 않습니다.",
            de: "Blockiert: Go2China unterstützt nur legale Waren und bietet keinerlei Preisinfos für Fälschungen oder Replikamärkte."
        )
    }

    public static func guideCommissionBlockedNotice(_ l: LioLanguage) -> String {
        l.pick(
            en: "Blocked: Go2China strictly forbids guide commissions, shopping kickbacks, or rebates and only shows transparent reference ranges.",
            zh: "已拦截：Go2China 严禁任何导购返佣、回扣或提成引导，仅提供公开透明的正规商品价格区间。",
            fr: "Bloqué : Go2China interdit strictement toute commission de guide, rétrocommission ou ristourne cachée.",
            ja: "ブロック：Go2Chinaは案内リベート・紹介料・キックバックを厳禁し、透明な正規参考価格帯のみ表示します。",
            ru: "Заблокировано: Go2China строго запрещает комиссии гидов, откаты и скрытые реферальные сборы.",
            es: "Bloqueado: Go2China prohíbe estrictamente comisiones de guías, sobornos o reembolsos ocultos.",
            ko: "차단됨: Go2China는 가이드 리베이트·수수료·커미션 유도를 엄격히 금지하며 투명한 정품 참고 시세만 제공합니다.",
            de: "Blockiert: Go2China verbietet Guide-Provisionen, Kickbacks oder verdeckte Rabatte strikt."
        )
    }

    public static func otcClinicalBlockedNotice(_ l: LioLanguage) -> String {
        l.pick(
            en: "Blocked: clinical diagnosis, prescription, dosage, or cure wording is not allowed. Only non-clinical physical packaging marks are supported; show this box directly to a licensed pharmacist.",
            zh: "已拦截：严禁临床诊断、处方推荐、用药剂量或疗效保证内容；此处仅支持非临床包装物理标识识别，请将药盒直接出示给执业药师。",
            fr: "Bloqué : aucun diagnostic clinique, prescription, posologie ou promesse de guérison n’est autorisé ; seuls les marquages physiques non cliniques sont reconnus. Montre la boîte à un pharmacien agréé.",
            ja: "ブロック：臨床診断・処方・服用量・治癒保証に関する内容は扱えません。非臨床の外箱物理表示のみ対応します。箱を薬剤師へ提示してください。",
            ru: "Заблокировано: клиническая диагностика, рецепты, дозировки и обещания излечения запрещены; распознаются только физические маркировки упаковки. Покажи коробку фармацевту.",
            es: "Bloqueado: no se admiten diagnósticos clínicos, recetas, dosis ni promesas de cura; solo marcas físicas del envase. Muestra la caja a un farmacéutico autorizado.",
            ko: "차단됨: 임상 진단·처방·복용량·치료 보장 문구는 허용되지 않으며 비임상 포장 물리 표시만 인식합니다. 약 상자를 면허 약사에게 보여주세요.",
            de: "Blockiert: Klinische Diagnosen, Rezepte, Dosierungen oder Heilversprechen sind unzulässig; nur nicht-klinische Packungsmerkmale werden erkannt. Zeige die Packung in einer Apotheke."
        )
    }

    public static func ocrNoTextFoundNotice(_ l: LioLanguage) -> String {
        l.pick(
            en: "No clear text was detected in the selected photo. Try a sharper image or paste the text directly.",
            zh: "未在图片中识别到清晰文字，请换一张更清晰的照片或直接粘贴文字。",
            fr: "Aucun texte lisible n’a été détecté sur cette photo. Essaie une image plus nette ou colle le texte.",
            ja: "選択した写真から鮮明な文字を認識できませんでした。別の写真を選ぶか直接入力してください。",
            ru: "На выбранном фото не удалось распознать чёткий текст. Попробуй более резкое фото или вставь текст вручную.",
            es: "No se detectó texto nítido en la foto seleccionada. Prueba con una imagen más clara o pega el texto.",
            ko: "선택한 사진에서 선명한 글자를 인식하지 못했습니다. 더 또렷한 사진을 고르거나 문구를 직접 붙여넣으세요.",
            de: "Auf dem gewählten Foto wurde kein klarer Text erkannt. Versuche ein schärferes Bild oder füge den Text direkt ein."
        )
    }

    public static func ocrLoadFailedNotice(_ l: LioLanguage) -> String {
        l.pick(
            en: "Unable to load that photo or the image file is too large. Choose another photo from your library.",
            zh: "无法加载所选图片或文件过大，请重新从相册选择照片。",
            fr: "Impossible de charger cette photo ou le fichier est trop volumineux. Choisis une autre photo.",
            ja: "選択した写真を読み込めないか容量が大きすぎます。別の写真を選び直してください。",
            ru: "Не удалось загрузить фото или файл слишком большой. Выбери другое фото из галереи.",
            es: "No se pudo cargar la foto o el archivo es demasiado grande. Elige otra foto de tu galería.",
            ko: "선택한 사진을 불러올 수 없거나 용량이 너무 큽니다. 앨범에서 다른 사진을 선택하세요.",
            de: "Das Foto konnte nicht geladen werden oder ist zu groß. Bitte wähle ein anderes Bild aus deiner Mediathek."
        )
    }

    /// Russian CLDR plural helper (1 / 2-4 / 5+ / 11-14 / 21) for item counts.
    public static func matchedControlsCount(_ count: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: return count == 1 ? "1 control matched" : "\(count) controls matched"
        case .chinese: return "已识别 \(count) 个常见点餐按钮"
        case .french: return count == 1 ? "1 bouton reconnu" : "\(count) boutons reconnus"
        case .japanese: return "\(count)件の注文ボタンを検出"
        case .russian:
            let mod10 = count % 10
            let mod100 = count % 100
            if mod10 == 1 && mod100 != 11 { return "Найдена \(count) кнопка" }
            if (2...4).contains(mod10) && !(12...14).contains(mod100) { return "Найдено \(count) кнопки" }
            return "Найдено \(count) кнопок"
        case .spanish: return count == 1 ? "1 botón detectado" : "\(count) botones detectados"
        case .korean: return "주문 버튼 \(count)개 인식됨"
        case .german: return count == 1 ? "1 Taste erkannt" : "\(count) Tasten erkannt"
        }
    }

    public static func expenseItemsCount(_ count: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: return count == 1 ? "1 expense item" : "\(count) expense items"
        case .chinese: return "共 \(count) 笔报销记录"
        case .french: return count == 1 ? "1 dépense" : "\(count) dépenses"
        case .japanese: return "経費 \(count)件"
        case .russian:
            let mod10 = count % 10
            let mod100 = count % 100
            if mod10 == 1 && mod100 != 11 { return "\(count) запись расхода" }
            if (2...4).contains(mod10) && !(12...14).contains(mod100) { return "\(count) записи расхода" }
            return "\(count) записей расхода"
        case .spanish: return count == 1 ? "1 gasto" : "\(count) gastos"
        case .korean: return "경비 \(count)건"
        case .german: return count == 1 ? "1 Spesenposten" : "\(count) Spesenposten"
        }
    }

    public static func showBrightFaceButton(_ l: LioLanguage) -> String {
        l.pick(
            en: "Show Full-Screen Chinese Card",
            zh: "全屏亮出纯中文大字卡",
            fr: "Afficher la carte en chinois plein écran",
            ja: "中国語大文字カードを全画面表示",
            ru: "Показать карточку на китайском во весь экран",
            es: "Mostrar tarjeta en chino a pantalla completa",
            ko: "중국어 큰 글씨 카드 전체 화면 보기",
            de: "Chinesische Großschrift-Karte im Vollbild zeigen"
        )
    }

    public static func loadSampleButton(_ l: LioLanguage) -> String {
        l.pick(
            en: "Try Offline Sample",
            zh: "填入离线示例",
            fr: "Essayer un exemple hors ligne",
            ja: "オフライン例を入力",
            ru: "Офлайн-пример",
            es: "Probar ejemplo sin conexión",
            ko: "오프라인 예시 채우기",
            de: "Offline-Beispiel laden"
        )
    }

    public static func scanScreenshotButton(_ l: LioLanguage) -> String {
        l.pick(
            en: "Pick Photo (On-Device OCR)",
            zh: "从相册选图本机识别",
            fr: "Choisir une photo (OCR local)",
            ja: "写真から端末内OCR認識",
            ru: "Выбрать фото (локальный OCR)",
            es: "Elegir foto (OCR local)",
            ko: "앨범 사진 선택 (기기 내 OCR)",
            de: "Foto wählen (lokale OCR)"
        )
    }
}

/// Curated offline datasets and deterministic local analyzers for Build 113-D.
public enum LioSurvivalBridgeData {
    // MARK: - 1. WeChat / Alipay Table-QR Ordering Glossary

    public static let tableQRGlossary: [LioTableQRGlossaryItem] = [
        LioTableQRGlossaryItem(
            id: "dine_in",
            category: .diningMode,
            zhLabel: "堂食",
            aliasesZH: ["堂食", "店内就餐", "在店吃"],
            pinyin: "táng shí",
            meaning: LioSurvivalBridgeText(
                en: "Dine-in (eat at your table)",
                zh: "堂食（在餐厅内就餐）",
                fr: "Sur place (à ta table)",
                ja: "店内飲食（テーブルで食事）",
                ru: "В зале (за столиком)",
                es: "Comer en el local (en mesa)",
                ko: "매장 식사 (테이블 식사)",
                de: "Vor Ort essen (am Tisch)"
            ),
            actionTip: LioSurvivalBridgeText(
                en: "Tap this first after scanning the table QR so dishes come to your table.",
                zh: "扫码后先点「堂食」，菜品将直接送到你所在的桌号。",
                fr: "Choisis cette option après le scan pour être servi à ta table.",
                ja: "QRスキャン後に選ぶと料理がテーブルへ届きます。",
                ru: "Выбери этот пункт после скана QR, чтобы блюда принесли к столу.",
                es: "Elige esta opción tras escanear el QR para que sirvan en tu mesa.",
                ko: "QR 스캔 후 선택하면 음식이 테이블로 서빙됩니다.",
                de: "Wähle dies nach dem QR-Scan, damit das Essen an deinen Tisch kommt."
            )
        ),
        LioTableQRGlossaryItem(
            id: "takeout",
            category: .diningMode,
            zhLabel: "外带 / 打包",
            aliasesZH: ["外带", "打包", "自提", "外带打包"],
            pinyin: "wài dài / dǎ bāo",
            meaning: LioSurvivalBridgeText(
                en: "Takeaway / pack to go",
                zh: "外带 / 打包带走",
                fr: "À emporter",
                ja: "テイクアウト・持ち帰り",
                ru: "С собой / навынос",
                es: "Para llevar",
                ko: "포장 / 테이크아웃",
                de: "Zum Mitnehmen"
            ),
            actionTip: LioSurvivalBridgeText(
                en: "Collect at the counter with your order number; a 1–2 RMB box charge may apply.",
                zh: "凭取餐号在柜台领取，部分门店会收 1–2 元打包盒费。",
                fr: "Retrait au comptoir avec ton numéro ; 1–2 RMB d’emballage possibles.",
                ja: "番号でカウンター受取。容器代（1〜2元）がかかる場合があります。",
                ru: "Забери у стойки по номеру заказа; возможна доплата 1–2 юаня за бокс.",
                es: "Recoge en barra con tu número; puede aplicarse 1–2 RMB por envase.",
                ko: "주문 번호로 카운터에서 수령하며 용기비 1~2위안이 추가될 수 있습니다.",
                de: "Abholung an der Theke mit Nummer; ggf. 1–2 RMB Verpackungsgebühr."
            )
        ),
        LioTableQRGlossaryItem(
            id: "no_spicy",
            category: .spiceFlavor,
            zhLabel: "免辣 / 不辣",
            aliasesZH: ["免辣", "不辣", "不要辣", "去辣"],
            pinyin: "miǎn là / bù là",
            meaning: LioSurvivalBridgeText(
                en: "No spice / zero chili",
                zh: "免辣 / 完全不放辣椒",
                fr: "Sans piment / non épicé",
                ja: "辛さなし（唐辛子抜き）",
                ru: "Без острого / без перца",
                es: "Sin picante / nada de chile",
                ko: "안 맵게 / 고추 빼기",
                de: "Nicht scharf / ohne Chili"
            ),
            actionTip: LioSurvivalBridgeText(
                en: "Sichuan/Hunan broths can still be mildly hot; confirm with the Chinese allergy/diet card.",
                zh: "川湘菜底汤可能自带微辣，严格忌辣建议配合下方纯中文大字卡确认。",
                fr: "Dans les restos du Sichuan/Hunan, le bouillon peut rester relevé ; confirme avec la carte.",
                ja: "四川・湖南料理のスープは辛味が残る場合があるため大文字カードでも確認を。",
                ru: "В сычуаньских и хунаньских местах бульон бывает острым — покажи карточку.",
                es: "En locales de Sichuan/Hunan el caldo base puede picar; confirma con la tarjeta.",
                ko: "사천·후난 식당은 기본 육수가 매울 수 있으니 큰 글씨 카드로 확인하세요.",
                de: "In Sichuan-/Hunan-Lokalen kann die Grundbrühe scharf sein; mit der Karte absichern."
            )
        ),
        LioTableQRGlossaryItem(
            id: "mild_spicy",
            category: .spiceFlavor,
            zhLabel: "微辣",
            aliasesZH: ["微辣", "少辣"],
            pinyin: "wēi là",
            meaning: LioSurvivalBridgeText(
                en: "Mildly spicy",
                zh: "微辣（轻微辣度）",
                fr: "Légèrement épicé",
                ja: "ピリ辛（控えめ）",
                ru: "Слабоострый",
                es: "Poco picante",
                ko: "약간 매운맛",
                de: "Leicht scharf"
            ),
            actionTip: LioSurvivalBridgeText(
                en: "In Chengdu/Chongqing, mild often feels medium elsewhere; pick 免辣 if sensitive.",
                zh: "成都/重庆等地「微辣」体感往往较辣，不耐辣优先选「免辣」。",
                fr: "À Chengdu/Chongqing, « léger » équivaut souvent à moyen ailleurs.",
                ja: "成都・重慶では「微辣」でも中辛相当のことがあります。",
                ru: "В Чэнду и Чунцине «слабоострый» часто ощущается как средне-острый.",
                es: "En Chengdu/Chongqing el nivel suave puede sentirse medio-alto.",
                ko: "청두·충칭에서는 약간 매운맛도 꽤 매울 수 있습니다.",
                de: "In Chengdu/Chongqing entspricht „mild“ oft mittelscharf anderswo."
            )
        ),
        LioTableQRGlossaryItem(
            id: "less_ice",
            category: .iceSugar,
            zhLabel: "少冰 / 去冰",
            aliasesZH: ["少冰", "去冰", "常温", "热饮"],
            pinyin: "shǎo bīng / qù bīng",
            meaning: LioSurvivalBridgeText(
                en: "Less ice / no ice",
                zh: "少冰 / 去冰（奶茶咖啡常用）",
                fr: "Peu de glaçons / sans glaçons",
                ja: "氷少なめ・氷なし",
                ru: "Меньше льда / без льда",
                es: "Poco hielo / sin hielo",
                ko: "얼음 적게 / 얼음 빼기",
                de: "Wenig Eis / ohne Eis"
            ),
            actionTip: LioSurvivalBridgeText(
                en: "No ice is still chilled; tap 常温 for room temperature or 热 for hot.",
                zh: "「去冰」仍为冷饮；想要常温或热饮请选「常温」或「热」。",
                fr: "« Sans glaçons » reste frais ; choisis 常温 (ambiant) ou 热 (chaud).",
                ja: "「去冰」は冷たいままです。常温は「常温」、ホットは「热」を選択。",
                ru: "«Без льда» остаётся холодным; для комнатной выбери 常温, для горячего — 热.",
                es: "«Sin hielo» sigue frío; elige 常温 para temperatura ambiente o 热 para caliente.",
                ko: "‘얼음 빼기’도 차갑습니다. 상온은 常温, 따뜻한 음료는 热을 고르세요.",
                de: "„Ohne Eis“ bleibt gekühlt; wähle 常温 für Zimmertemperatur oder 热 für heiß."
            )
        ),
        LioTableQRGlossaryItem(
            id: "less_sugar",
            category: .iceSugar,
            zhLabel: "少糖 / 无糖",
            aliasesZH: ["少糖", "半糖", "微糖", "无糖", "不另外加糖"],
            pinyin: "shǎo táng / wú táng",
            meaning: LioSurvivalBridgeText(
                en: "Less sugar / no added sugar",
                zh: "少糖 / 微糖 / 不另外加糖",
                fr: "Moins sucré / sans sucre ajouté",
                ja: "甘さ控えめ・無糖",
                ru: "Меньше сахара / без сахара",
                es: "Menos azúcar / sin azúcar añadido",
                ko: "덜 달게 / 무가당",
                de: "Weniger Zucker / ohne Zuckerzusatz"
            ),
            actionTip: LioSurvivalBridgeText(
                en: "Skips extra syrup, though boba pearls or fruit jam may still taste sweet.",
                zh: "「不另外加糖」指不额外加糖浆，但珍珠或果酱本身可能含糖。",
                fr: "Sans sirop ajouté, mais perles ou confitures peuvent rester sucrées.",
                ja: "シロップは入りませんが、タピオカや果肉ソース自体は甘い場合があります。",
                ru: "Сироп не добавляют, но топпинги могут содержать сахар.",
                es: "Omite el jarabe extra, aunque perlas o fruta pueden llevar azúcar.",
                ko: "시럽은 빠지지만 펄이나 과일청 자체에는 당분이 있을 수 있습니다.",
                de: "Kein zusätzlicher Sirup; Toppings können dennoch Zucker enthalten."
            )
        ),
        LioTableQRGlossaryItem(
            id: "no_cilantro",
            category: .dietaryExclusion,
            zhLabel: "不要香菜 / 葱蒜",
            aliasesZH: ["不要香菜", "免香菜", "不要葱", "不要蒜", "忌口备注"],
            pinyin: "bú yào xiāng cài",
            meaning: LioSurvivalBridgeText(
                en: "No cilantro / no scallion or garlic",
                zh: "不要香菜 / 免葱蒜",
                fr: "Sans coriandre / sans ciboule ni ail",
                ja: "パクチー抜き・ネギ・ニンニク抜き",
                ru: "Без кинзы / без лука и чеснока",
                es: "Sin cilantro / sin cebolleta ni ajo",
                ko: "고수 빼기 / 파·마늘 빼기",
                de: "Ohne Koriander / ohne Frühlingszwiebel & Knoblauch"
            ),
            actionTip: LioSurvivalBridgeText(
                en: "Found under the Notes/Remarks box right before confirming your order.",
                zh: "常见于确认页底部「备注 / 忌口」快捷标签，点击即可填入。",
                fr: "Se trouve dans la zone Remarques juste avant de confirmer la commande.",
                ja: "注文確定直前の「備考（备注）」欄のクイックタグから選べます。",
                ru: "Находится в быстрых тегах поля «Примечание» перед подтверждением заказа.",
                es: "Aparece como etiqueta rápida en Notas justo antes de confirmar.",
                ko: "주문 확정 직전 ‘메모(备注)’ 칸의 빠른 태그에서 바로 고를 수 있습니다.",
                de: "Steht als Schnell-Tag im Notizfeld direkt vor dem Bestätigen."
            )
        ),
        LioTableQRGlossaryItem(
            id: "add_to_cart",
            category: .checkoutAction,
            zhLabel: "加入购物车 / 选好了",
            aliasesZH: ["加入购物车", "选好了", "加购"],
            pinyin: "xuǎn hǎo le",
            meaning: LioSurvivalBridgeText(
                en: "Add to cart / Done selecting",
                zh: "加入购物车 / 选好了（进入核对页）",
                fr: "Ajouter au panier / J’ai choisi",
                ja: "カートに追加・注文確認へ",
                ru: "В корзину / Выбрано",
                es: "Añadir al carrito / Listo",
                ko: "장바구니 담기 / 선택 완료",
                de: "In den Warenkorb / Fertig"
            ),
            actionTip: LioSurvivalBridgeText(
                en: "Bottom-right main button; opens order review without charging you yet.",
                zh: "页面右下角主按钮；点「选好了」先核对菜品，尚未扣款。",
                fr: "Bouton en bas à droite ; ouvre le récapitulatif avant tout paiement.",
                ja: "右下のメインボタン。確認画面に進むだけでまだ決済されません。",
                ru: "Кнопка внизу справа; открывает проверку заказа без списания.",
                es: "Botón abajo a la derecha; abre la revisión sin cobrar aún.",
                ko: "우측 하단 버튼으로, 바로 결제되지 않고 주문 확인 화면으로 이동합니다.",
                de: "Taste unten rechts; öffnet zuerst die Übersicht ohne Abbuchung."
            )
        ),
        LioTableQRGlossaryItem(
            id: "place_order",
            category: .checkoutAction,
            zhLabel: "下单 / 提交订单",
            aliasesZH: ["下单", "提交订单", "确认下单", "立即下单"],
            pinyin: "xià dān",
            meaning: LioSurvivalBridgeText(
                en: "Place order / send to kitchen",
                zh: "下单 / 提交给后厨制作",
                fr: "Passer commande / envoyer en cuisine",
                ja: "注文を確定（厨房へ送信）",
                ru: "Оформить заказ / на кухню",
                es: "Realizar pedido / enviar a cocina",
                ko: "주문하기 / 주방 전송",
                de: "Bestellung an die Küche senden"
            ),
            actionTip: LioSurvivalBridgeText(
                en: "Some spots send straight to the kitchen (pay later); others ask to pay upfront.",
                zh: "部分餐厅「先吃后付」会直接下单，另一些门店会先跳转微信/支付宝付款。",
                fr: "Certains restos envoient en cuisine (paiement après), d’autres font payer avant.",
                ja: "後払い店はすぐ調理開始、先払い店は決済画面へ進みます。",
                ru: "Где-то заказ сразу идёт на кухню (оплата позже), а где-то предоплата.",
                es: "Algunos locales envían directo a cocina y otros cobran al momento.",
                ko: "후불 매장은 바로 조리되며 선불 매장은 결제 화면으로 넘어갑니다.",
                de: "Manche Lokale kochen sofort (Zahlung später), andere kassieren vorab."
            )
        ),
        LioTableQRGlossaryItem(
            id: "pay_bill",
            category: .checkoutAction,
            zhLabel: "结账 / 去结算 / 买单",
            aliasesZH: ["结账", "去结算", "买单", "立即支付", "确认支付"],
            pinyin: "jié zhàng / mǎi dān",
            meaning: LioSurvivalBridgeText(
                en: "Pay bill / Finalize payment",
                zh: "结账 / 买单（发起支付）",
                fr: "Payer l’addition",
                ja: "お会計・決済へ進む",
                ru: "Оплатить счёт",
                es: "Pagar la cuenta",
                ko: "결제하기 / 계산하기",
                de: "Bezahlen / Zur Kasse"
            ),
            actionTip: LioSurvivalBridgeText(
                en: "Review tea/cover fee & total first; foreign cards over ¥200 may incur a 3% fee.",
                zh: "付款前确认茶位费与总额；外卡单笔超 200 元可能收 3% 手续费。",
                fr: "Vérifie le total avant de payer ; au-delà de 200 RMB par carte étrangère, 3 % de frais possibles.",
                ja: "席料と合計を確認。海外カードは200元超で3%手数料がかかる場合があります。",
                ru: "Проверь сумму и сбор за чай; свыше 200 юаней по иностранной карте возможна комиссия 3 %.",
                es: "Revisa el total; más de 200 RMB con tarjeta extranjera puede incluir 3 % de comisión.",
                ko: "자릿세와 합계를 확인하세요. 해외카드 200위안 초과 시 3% 수수료가 붙을 수 있습니다.",
                de: "Prüfe Summe & Gedeck; über 200 RMB fallen bei Auslandskarten oft 3 % Gebühr an."
            )
        ),
        LioTableQRGlossaryItem(
            id: "call_staff",
            category: .serviceInvoice,
            zhLabel: "呼叫服务员",
            aliasesZH: ["呼叫服务员", "叫服务员", "呼叫"],
            pinyin: "hū jiào fú wù yuán",
            meaning: LioSurvivalBridgeText(
                en: "Call staff to your table",
                zh: "呼叫服务员到桌边协助",
                fr: "Appeler un serveur à ta table",
                ja: "店員をテーブルへ呼ぶ",
                ru: "Позвать официанта",
                es: "Llamar al camarero",
                ko: "직원 호출",
                de: "Personal an den Tisch rufen"
            ),
            actionTip: LioSurvivalBridgeText(
                en: "Great for utensils, mini-program help, or showing your big-text allergy card.",
                zh: "需要餐具、不会操作小程序或确认过敏时点此按钮并出示大字卡。",
                fr: "Pratique pour des couverts, de l’aide ou montrer ta carte d’allergies.",
                ja: "カトラリー追加やアレルギー確認時に押して大文字カードを提示しましょう。",
                ru: "Удобно для приборов, помощи или показа карточки аллергии.",
                es: "Útil para pedir cubiertos, ayuda o mostrar tu tarjeta de alergias.",
                ko: "수저 요청이나 알레르기 확인이 필요할 때 누르고 큰 글씨 카드를 보여주세요.",
                de: "Ideal für Besteck, Hilfe oder zum Vorzeigen deiner Allergiekarte."
            )
        ),
        LioTableQRGlossaryItem(
            id: "request_fapiao",
            category: .serviceInvoice,
            zhLabel: "开发票 / 数电票",
            aliasesZH: ["开发票", "数电票", "电子发票", "发票"],
            pinyin: "kāi fā piào / shù diàn piào",
            meaning: LioSurvivalBridgeText(
                en: "Request invoice / Digital E-Fapiao",
                zh: "申请开具电子发票 / 数电票",
                fr: "Demander une facture / E-Fapiao",
                ja: "領収書・電子発票（数電票）を申請",
                ru: "Запросить счёт-фактуру / E-Fapiao",
                es: "Solicitar factura / E-Fapiao",
                ko: "영수증 / 전자 영수증(수뎬퍄오) 요청",
                de: "Rechnung / E-Fapiao anfordern"
            ),
            actionTip: LioSurvivalBridgeText(
                en: "Save the merchant summary and tag it as E-Fapiao or General Fapiao in Expense Pack.",
                zh: "商旅报销可保留消费凭证并在「英文报销单」中标记数电票或普通发票类别。",
                fr: "Garde le justificatif et classe-le en E-Fapiao ou facture dans le Pack frais.",
                ja: "出張精算用に控えを保存し、精算パックで数電票／普通発票に分類できます。",
                ru: "Сохрани чек и отметь категорию e-fapiao / обычный счёт в пакете расходов.",
                es: "Guarda el comprobante y clasifícalo como E-Fapiao o factura en el Pack de gastos.",
                ko: "증빙을 보관하고 정산팩에서 전자·일반 영수증 유형을 지정하세요.",
                de: "Bewahre den Beleg auf und markiere ihn im Spesenpaket als E-Fapiao oder Fapiao."
            )
        ),
    ]

    // MARK: - 2. GB 7718 Allergen Scanner Profiles

    private struct AllergenRule {
        let allergen: LioFoodAllergen
        let gb7718Code: String
        let zhCardLabel: String
        let directZH: [String]
        let directEN: [String]
        let hiddenSauceZH: [String]
        let hiddenSauceNote: LioSurvivalBridgeText
    }

    private static let allergenRules: [AllergenRule] = [
        AllergenRule(
            allergen: .peanut,
            gb7718Code: "GB7718-Peanut",
            zhCardLabel: "花生及花生油",
            directZH: ["花生", "落花生", "花生米", "花生碎", "花生酱", "花生油", "宫保", "口水鸡"],
            directEN: ["peanut", "groundnut", "kung pao"],
            hiddenSauceZH: ["沙茶酱", "花生油", "麻酱", "红油调料"],
            hiddenSauceNote: LioSurvivalBridgeText(
                en: "Peanut oil and shacha sauce are common in stir-fries and cold dishes.",
                zh: "粤菜、湘菜与凉拌菜常用花生油或沙茶酱，请确认烹饪用油。",
                fr: "Huile d’arachide et sauce shacha fréquentes dans les plats sautés et froids.",
                ja: "炒め物や冷菜には落花生油・沙茶醤が使われやすいため調理油を確認してください。",
                ru: "Арахисовое масло и соус шача часто используют в жарке и холодных закусках.",
                es: "El aceite de cacahuete y la salsa shacha son frecuentes en salteados y platos fríos.",
                ko: "볶음·냉채 요리에 땅콩기름이나 사차소스가 자주 쓰입니다.",
                de: "Erdnussöl und Shacha-Soße sind bei Pfannengerichten und kalten Speisen verbreitet."
            )
        ),
        AllergenRule(
            allergen: .treeNuts,
            gb7718Code: "GB7718-TreeNuts",
            zhCardLabel: "坚果（核桃、腰果、杏仁等）",
            directZH: ["坚果", "核桃", "腰果", "杏仁", "巴旦木", "开心果", "松子", "榛子"],
            directEN: ["walnut", "cashew", "almond", "pistachio", "pine nut", "hazelnut", "tree nut"],
            hiddenSauceZH: ["五仁", "杏仁露", "核桃露", "坚果碎"],
            hiddenSauceNote: LioSurvivalBridgeText(
                en: "Chinese pastries, nut-milk drinks, and cold dish toppings often include mixed tree nuts.",
                zh: "中式糕点、杏仁露/核桃露饮品及凉菜撒料常含多种坚果。",
                fr: "Pâtisseries, boissons aux amandes et garnitures contiennent souvent des fruits à coque.",
                ja: "中華菓子・杏仁ドリンク・前菜トッピングにナッツ類が入ることがあります。",
                ru: "Выпечка, ореховые напитки и посыпки часто содержат разные орехи.",
                es: "Pastelería, bebidas de almendra y toppings suelen contener frutos secos.",
                ko: "중식 디저트·아몬드 음료·냉채 토핑에 견과류가 들어갈 수 있습니다.",
                de: "Gebäck, Nussgetränke und Toppings enthalten oft gemischte Schalenfrüchte."
            )
        ),
        AllergenRule(
            allergen: .shellfish,
            gb7718Code: "GB7718-Crustaceans",
            zhCardLabel: "虾蟹贝类海鲜",
            directZH: ["虾", "蟹", "螃蟹", "龙虾", "虾仁", "虾皮", "扇贝", "蛤蜊", "生蚝", "牡蛎", "海鲜", "贝类"],
            directEN: ["shrimp", "prawn", "crab", "lobster", "oyster", "clam", "scallop", "shellfish"],
            hiddenSauceZH: ["蚝油", "XO酱", "沙茶酱", "虾酱", "虾油", "海鲜酱"],
            hiddenSauceNote: LioSurvivalBridgeText(
                en: "Even vegetable stir-fries often contain oyster sauce (蚝油), dried shrimp (虾皮), or XO sauce.",
                zh: "清炒时蔬也常加「蚝油」「虾皮」或「XO酱」提鲜，点餐时须特别提醒免放。",
                fr: "Même les légumes sautés utilisent souvent sauce huître (蚝油) ou sauce XO.",
                ja: "野菜炒めにもオイスターソース（蚝油）や干しエビがよく使われます。",
                ru: "Даже в овощные блюда часто добавляют устричный соус (蚝油) и сушёные креветки.",
                es: "Incluso las verduras salteadas suelen llevar salsa de ostras (蚝油) o salsa XO.",
                ko: "채소 볶음에도 굴소스(蚝油)나 건새우가 자주 들어갑니다.",
                de: "Selbst Gemüsegerichte enthalten oft Austernsauce (蚝油) oder XO-Soße."
            )
        ),
        AllergenRule(
            allergen: .fish,
            gb7718Code: "GB7718-Fish",
            zhCardLabel: "鱼类及鱼制品",
            directZH: ["鱼", "三文鱼", "鳕鱼", "鲈鱼", "黄花鱼", "鱼丸", "鱼豆腐", "金枪鱼"],
            directEN: ["fish", "salmon", "cod", "tuna", "anchovy", "bonito"],
            hiddenSauceZH: ["鱼露", "鲣鱼", "木鱼花", "鱼汤"],
            hiddenSauceNote: LioSurvivalBridgeText(
                en: "Broths and dipping sauces may use fish sauce (鱼露) or bonito stock.",
                zh: "部分潮汕或东南亚风味汤底与蘸料含鱼露，点餐前请确认。",
                fr: "Certains bouillons et sauces contiennent de la sauce de poisson (鱼露).",
                ja: "スープやつけダレに魚醤（鱼露）やかつおだしが含まれる場合があります。",
                ru: "Бульоны и соусы могут содержать рыбный соус (鱼露).",
                es: "Algunos caldos y salsas llevan salsa de pescado (鱼露).",
                ko: "일부 육수와 디핑 소스에 피시소스(鱼露)가 들어갈 수 있습니다.",
                de: "Brühen und Dips können Fischsauce (鱼露) enthalten."
            )
        ),
        AllergenRule(
            allergen: .egg,
            gb7718Code: "GB7718-Egg",
            zhCardLabel: "鸡蛋及蛋制品",
            directZH: ["鸡蛋", "蛋", "鸭蛋", "皮蛋", "咸蛋", "蛋花", "蛋黄", "蛋白", "蛋炒饭", "蛋糕"],
            directEN: ["egg", "omelette", "mayonnaise", "custard"],
            hiddenSauceZH: ["蛋黄酱", "沙拉酱", "蛋清上浆"],
            hiddenSauceNote: LioSurvivalBridgeText(
                en: "Velveted meat slices often use egg white, and fresh noodles or mayo sauces may contain egg.",
                zh: "滑炒肉片常用蛋清上浆，部分面条与沙拉酱亦含鸡蛋成分。",
                fr: "Les viandes sautées utilisent souvent du blanc d’œuf ; nouilles et mayo aussi.",
                ja: "炒め物の肉に卵白を使う場合があり、麺やマヨネーズにも注意が必要です。",
                ru: "Мясо для жарки часто маринуют с яичным белком; лапша и майонез тоже содержат яйца.",
                es: "Muchas carnes salteadas llevan clara de huevo, igual que fideos o salsas.",
                ko: "볶음 고기 밑간에 달걀흰자가 쓰이거나 면·마요네즈에 달걀이 포함될 수 있습니다.",
                de: "Fleisch wird oft mit Eiweiß zart gemacht; auch Nudeln und Mayonnaise enthalten oft Ei."
            )
        ),
        AllergenRule(
            allergen: .milk,
            gb7718Code: "GB7718-Dairy",
            zhCardLabel: "牛奶及乳制品",
            directZH: ["牛奶", "奶", "乳", "奶油", "芝士", "奶酪", "黄油", "酸奶", "奶茶", "奶盖"],
            directEN: ["milk", "dairy", "cream", "cheese", "butter", "yogurt", "whey"],
            hiddenSauceZH: ["炼乳", "植脂末", "奶精", "淡奶"],
            hiddenSauceNote: LioSurvivalBridgeText(
                en: "Milk teas, cafés, and pastries frequently use condensed milk or milk powder.",
                zh: "港式茶餐厅、奶茶与烘焙甜品常含炼乳、淡奶或乳粉。",
                fr: "Thés au lait et pâtisseries utilisent souvent du lait concentré ou en poudre.",
                ja: "ミルクティーや中華スイーツには練乳・乳成分がよく使われます。",
                ru: "В напитках с чаем и выпечке часто используют сгущённое или сухое молоко.",
                es: "Los tés con leche y postres suelen llevar leche condensada o en polvo.",
                ko: "밀크티와 디저트에 연유·분유·유크림이 자주 포함됩니다.",
                de: "Milchtee und Gebäck enthalten häufig Kondensmilch oder Milchpulver."
            )
        ),
        AllergenRule(
            allergen: .wheat,
            gb7718Code: "GB7718-Gluten",
            zhCardLabel: "小麦及麸质（含面粉、酱油）",
            directZH: ["小麦", "面粉", "面条", "饺子", "包子", "馒头", "面筋", "麸质", "面包", "馄饨", "油条"],
            directEN: ["wheat", "gluten", "flour", "noodle", "dumpling", "bread"],
            hiddenSauceZH: ["酱油", "生抽", "老抽", "豆瓣酱", "甜面酱", "料酒"],
            hiddenSauceNote: LioSurvivalBridgeText(
                en: "Standard Chinese soy sauce (生抽/老抽), sweet bean paste, and doubanjiang usually contain wheat.",
                zh: "常规生抽/老抽、甜面酱与豆瓣酱大多含小麦发酵成分，无麸质人士须重点提醒。",
                fr: "Sauce soja classique (生抽/老抽) et doubanjiang contiennent généralement du blé.",
                ja: "中国の一般的な醤油（生抽・老抽）や豆板醤には小麦が含まれます。",
                ru: "Обычный соевый соус (生抽/老抽) и паста доубаньцзян обычно содержат пшеницу.",
                es: "La salsa de soja habitual (生抽/老抽) y el doubanjiang suelen contener trigo.",
                ko: "일반 간장(生抽·老抽)과 두반장에는 대부분 밀 성분이 포함되어 있습니다.",
                de: "Übliche Sojasauce (生抽/老抽) und Doubanjiang enthalten meist Weizen."
            )
        ),
        AllergenRule(
            allergen: .soy,
            gb7718Code: "GB7718-Soy",
            zhCardLabel: "大豆及豆制品（含酱油、豆腐）",
            directZH: ["大豆", "黄豆", "豆腐", "豆浆", "豆皮", "腐竹", "毛豆", "豆干"],
            directEN: ["soy", "soya", "tofu", "edamame", "miso"],
            hiddenSauceZH: ["酱油", "生抽", "老抽", "豆瓣酱", "豆豉", "大豆油"],
            hiddenSauceNote: LioSurvivalBridgeText(
                en: "Soy sauce, fermented black beans (豆豉), doubanjiang, and soybean oil are widely used.",
                zh: "酱油、豆瓣酱、豆豉及部分商用大豆油均来自大豆，请提前确认。",
                fr: "Sauce soja, haricots noirs fermentés (豆豉) et huile de soja sont très courants.",
                ja: "醤油・豆鼓・豆板醤・大豆油など多くの調味料に大豆が含まれます。",
                ru: "Соевый соус, доучи, доубаньцзян и соевое масло широко применяются на кухне.",
                es: "La salsa de soja, frijoles fermentados (豆豉) y aceite de soja se usan muy a menudo.",
                ko: "간장·두반장·두시·대두유 등 많은 양념에 대두 성분이 들어 있습니다.",
                de: "Sojasauce, fermentierte Bohnen (豆豉), Doubanjiang und Sojaöl sind weit verbreitet."
            )
        ),
        AllergenRule(
            allergen: .sesame,
            gb7718Code: "GB7718-Sesame",
            zhCardLabel: "芝麻及芝麻油",
            directZH: ["芝麻", "黑芝麻", "白芝麻", "芝麻酱", "麻酱", "香油", "麻油", "芝麻糊"],
            directEN: ["sesame", "tahini"],
            hiddenSauceZH: ["香油", "麻酱", "油碟", "辣椒油"],
            hiddenSauceNote: LioSurvivalBridgeText(
                en: "Cold dishes, hotpot dipping oil, and noodles often finish with sesame oil (香油).",
                zh: "凉拌菜、火锅油碟与拉面常淋香油（芝麻油）或麻酱，点餐时请提前声明。",
                fr: "Plats froids, fondues et nouilles utilisent souvent l’huile (香油) ou pâte de sésame.",
                ja: "冷菜・火鍋のつけダレ・麺類にはごま油（香油）や芝麻醤がよく使われます。",
                ru: "В салаты, соусы для хого и лапшу часто добавляют кунжутное масло (香油).",
                es: "Platos fríos, hotpot y fideos suelen llevar aceite de sésamo (香油).",
                ko: "냉채·훠궈 소스·면 요리에 참기름(香油)이나 깨소스가 자주 들어갑니다.",
                de: "Kalte Gerichte, Hotpot-Dips und Nudeln enthalten oft Sesamöl (香油)."
            )
        ),
    ]

    // MARK: - 3. ADR-0018 §2.4 Non-Clinical OTC Physical Packaging Mark Definitions (Full 8 Languages)

    private struct OTCFieldRule {
        let id: String
        let label: LioSurvivalBridgeText
    }

    private static let otcFieldRules: [OTCFieldRule] = [
        OTCFieldRule(
            id: "otc_badge",
            label: LioSurvivalBridgeText(
                en: "OTC Classification Mark (Red = Class A / Green = Class B)",
                zh: "OTC 红/绿分类标识（甲类红标 / 乙类绿标）",
                fr: "Marquage OTC (Rouge = A / Vert = B)",
                ja: "OTC赤・緑区分表示（甲類=赤 / 乙類=緑）",
                ru: "Маркировка OTC (красная A / зелёная B)",
                es: "Marca OTC (Rojo = A / Verde = B)",
                ko: "OTC 적·녹 구분 표시 (갑류=적색 / 을류=녹색)",
                de: "OTC-Marke (Rot = A / Grün = B)"
            )
        ),
        OTCFieldRule(
            id: "approval_number",
            label: LioSurvivalBridgeText(
                en: "NMPA Approval Code (国药准字)",
                zh: "国药准字批准文号",
                fr: "Code NMPA (国药准字)",
                ja: "NMPA承認番号（国薬準字）",
                ru: "Рег. код NMPA (国药准字)",
                es: "Código NMPA (国药准字)",
                ko: "중국 NMPA 허가번호 (국약준자)",
                de: "NMPA-Zulassungscode (国药准字)"
            )
        ),
        OTCFieldRule(
            id: "batch_expiry",
            label: LioSurvivalBridgeText(
                en: "Manufacture Date, Batch & Expiry / Storage",
                zh: "生产日期 / 批号 / 有效期与贮藏标识",
                fr: "Fabrication, lot, péremption & conservation",
                ja: "製造日・ロット番号・使用期限・保管表示",
                ru: "Дата выпуска, серия, срок годности и хранение",
                es: "Fabricación, lote, caducidad y conservación",
                ko: "제조일자·제조번호·유효기간 및 보관",
                de: "Herstellungsdatum, Charge, Haltbarkeit & Lagerung"
            )
        ),
        OTCFieldRule(
            id: "physical_route_mark",
            label: LioSurvivalBridgeText(
                en: "Physical Box Mark (External / Oral — Ask Pharmacist)",
                zh: "纯物理通用包装标识（外用 / 口服，详情请询药师）",
                fr: "Marquage physique (externe / oral — demande au pharmacien)",
                ja: "外箱物理表示（外用／経口 — 詳細は薬剤師へ）",
                ru: "Физическая отметка коробки (наружно / внутрь — спроси фармацевта)",
                es: "Marca física del envase (externo / oral — consulta al farmacéutico)",
                ko: "포장 물리 표기 (외용 / 경구 — 약사에게 확인)",
                de: "Physischer Packungshinweis (äußerlich / oral — Apotheke fragen)"
            )
        ),
    ]

    /// Strictly non-clinical physical packaging marks ONLY (ADR-0018 §2.4: zero unverified drug or ingredient mappings).
    public static let otcPhysicalPackagingMarks: [(zh: String, localized: LioSurvivalBridgeText)] = [
        ("乙类非处方药", LioSurvivalBridgeText(
            en: "Class B OTC (Green OTC physical badge)",
            zh: "乙类非处方药（绿色 OTC 物理标识）",
            fr: "OTC Classe B (badge OTC vert)",
            ja: "乙類OTC医薬品（緑色OTC物理表示）",
            ru: "Безрецептурный класс B (зелёный OTC)",
            es: "OTC Clase B (distintivo físico OTC verde)",
            ko: "을류 일반의약품 (녹색 OTC 물리 표시)",
            de: "OTC Klasse B (grünes OTC-Zeichen)"
        )),
        ("甲类非处方药", LioSurvivalBridgeText(
            en: "Class A OTC (Red OTC physical badge)",
            zh: "甲类非处方药（红色 OTC 物理标识）",
            fr: "OTC Classe A (badge OTC rouge)",
            ja: "甲類OTC医薬品（赤色OTC物理表示）",
            ru: "Безрецептурный класс A (красный OTC)",
            es: "OTC Clase A (distintivo físico OTC rojo)",
            ko: "갑류 일반의약품 (적색 OTC 물리 표시)",
            de: "OTC Klasse A (rotes OTC-Zeichen)"
        )),
        ("国药准字", LioSurvivalBridgeText(
            en: "NMPA Drug Approval Prefix",
            zh: "中国药监局药品批准文号物理前缀",
            fr: "Préfixe d’autorisation NMPA",
            ja: "NMPA医薬品承認番号の接頭表記",
            ru: "Префикс регистрации NMPA",
            es: "Prefijo de aprobación NMPA",
            ko: "중국 NMPA 의약품 허가번호 접두어",
            de: "NMPA-Arzneimittelzulassungs-Präfix"
        )),
        ("严禁口服", LioSurvivalBridgeText(
            en: "Do NOT swallow (external box warning mark — confirm with pharmacist)",
            zh: "严禁口服（外用物理警示标识，请勿吞服并向药师确认）",
            fr: "Ne PAS avaler (avertissement physique externe — confirme avec le pharmacien)",
            ja: "飲用・内服厳禁（外用物理警告表示 — 詳細は薬剤師へ確認）",
            ru: "НЕ глотать (предупреждение для наружного средства — уточни у фармацевта)",
            es: "NO ingerir (advertencia física externa — confirma con el farmacéutico)",
            ko: "복용 금지 (외용 물리 경고 표시 — 약사에게 확인)",
            de: "NICHT einnehmen (äußerlicher Warnhinweis — in der Apotheke klären)"
        )),
        ("外用", LioSurvivalBridgeText(
            en: "External use (physical box mark only — confirm with pharmacist)",
            zh: "外用（纯物理包装标识，详情请出示药盒咨询药师）",
            fr: "Usage externe (marquage physique uniquement — confirme avec le pharmacien)",
            ja: "外用（外箱物理表示のみ — 詳細は薬剤師へ確認）",
            ru: "Наружное применение (только отметка на коробке — уточни у фармацевта)",
            es: "Uso externo (marca física del envase — confirma con el farmacéutico)",
            ko: "외용 (포장 물리 표시 전용 — 상세 내용은 약사에게 확인)",
            de: "Äußerliche Anwendung (nur Packungsmerkmal — in der Apotheke klären)"
        )),
        ("口服", LioSurvivalBridgeText(
            en: "Oral box mark (physical box mark only — confirm with pharmacist)",
            zh: "口服（纯物理包装标识，详情请出示药盒咨询药师）",
            fr: "Voie orale (marquage physique uniquement — confirme avec le pharmacien)",
            ja: "経口（外箱物理表示のみ — 詳細は薬剤師へ確認）",
            ru: "Внутрь (только отметка на коробке — уточни у фармацевта)",
            es: "Vía oral (marca física del envase — confirma con el farmacéutico)",
            ko: "경구 (포장 물리 표시 전용 — 상세 내용은 약사에게 확인)",
            de: "Orale Kennzeichnung (nur Packungsmerkmal — in der Apotheke klären)"
        )),
        ("生产日期", LioSurvivalBridgeText(
            en: "Manufacture date mark",
            zh: "包装印刷生产日期标识",
            fr: "Date de fabrication imprimée",
            ja: "製造年月日表示",
            ru: "Дата изготовления",
            es: "Fecha de fabricación impresa",
            ko: "제조일자 표시",
            de: "Herstellungsdatum-Kennzeichnung"
        )),
        ("有效期", LioSurvivalBridgeText(
            en: "Expiry date / shelf-life mark",
            zh: "包装印刷有效期标识",
            fr: "Date de péremption / durée de validité",
            ja: "使用期限表示",
            ru: "Срок годности",
            es: "Fecha de caducidad / validez",
            ko: "유효기간 표시",
            de: "Haltbarkeits-Kennzeichnung"
        )),
        ("批号", LioSurvivalBridgeText(
            en: "Lot / batch number mark",
            zh: "包装印刷生产批号标识",
            fr: "Numéro de lot imprimé",
            ja: "製造ロット番号表示",
            ru: "Номер партии / серии",
            es: "Número de lote impreso",
            ko: "제조번호(로트) 표시",
            de: "Chargennummer-Kennzeichnung"
        )),
        ("密封保存", LioSurvivalBridgeText(
            en: "Store tightly sealed",
            zh: "密封保存（物理贮藏标识）",
            fr: "Conserver hermétiquement fermé",
            ja: "密閉して保管",
            ru: "Хранить плотно закрытым",
            es: "Conservar bien cerrado",
            ko: "밀봉 보관",
            de: "Dicht verschlossen lagern"
        )),
        ("避光", LioSurvivalBridgeText(
            en: "Protect from light",
            zh: "避光保存（物理贮藏标识）",
            fr: "À l’abri de la lumière",
            ja: "遮光して保管",
            ru: "Беречь от света",
            es: "Proteger de la luz",
            ko: "차광 보관",
            de: "Vor Licht schützen"
        )),
        ("阴凉干燥处", LioSurvivalBridgeText(
            en: "Cool, dry place",
            zh: "阴凉干燥处存放（物理贮藏标识）",
            fr: "Endroit frais et sec",
            ja: "冷暗所の乾燥した場所に保管",
            ru: "В прохладном сухом месте",
            es: "Lugar fresco y seco",
            ko: "서늘하고 건조한 곳 보관",
            de: "Kühl und trocken lagern"
        )),
    ]

    private static let otcNMPACodeExtractRegex = try! NSRegularExpression(
        pattern: #"(?:国药准字[A-Za-z]{1,2}\s*[0-9]{7,8}|国食健注[A-Za-z]\s*[0-9]{8})"#,
        options: []
    )
    private static let otcMfgDateExtractRegex = try! NSRegularExpression(
        pattern: #"生产日期\s*[:：]?\s*[0-9]{4}(?:[./年-][0-9]{1,2}(?:[./月-][0-9]{1,2}日?)?)?"#,
        options: []
    )
    private static let otcExpiryExtractRegex = try! NSRegularExpression(
        pattern: #"有效期(?:至)?\s*[:：]?\s*(?:[0-9]{4}[./年-][0-9]{1,2}(?:[./月-][0-9]{1,2}日?)?|[0-9]{1,3}\s*(?:个月|月|年|天))"#,
        options: []
    )
    private static let otcBatchExtractRegex = try! NSRegularExpression(
        pattern: #"(?:产品|生产)?批号\s*[:：]?\s*[A-Za-z0-9._-]{2,24}"#,
        options: []
    )
    private static let otcWordRegex = try! NSRegularExpression(
        pattern: #"\bOTC\b"#,
        options: [.caseInsensitive]
    )
    private static let otcNegatedOralRegex = try! NSRegularExpression(
        pattern: #"(?:严禁|禁止|不可|不得|不能|切勿|请勿|切忌|禁供|不供|[勿禁忌不非])[\s:：、,/，]*(?:(?:用于|供|内服|吞服|食用|饮用|直接)[\s或及与、,/，]*)*(?:口服|内服|吞服)"#,
        options: []
    )
    private static let otcNegatedExternalRegex = try! NSRegularExpression(
        pattern: #"(?:严禁|禁止|不可|不得|不能|切勿|请勿|切忌|禁供|不供|[勿禁忌不非])[\s:：、,/，]*(?:(?:用于|供|涂抹|外敷|直接)[\s或及与、,/，]*)*外用"#,
        options: []
    )

    // MARK: - 4. Legitimate Specialty & Trade Reference Anchors (Zero Counterfeit / Zero Kickback)

    public static let tradeBargainAnchors: [LioTradeBargainAnchor] = [
        LioTradeBargainAnchor(
            id: "hangzhou_silk_scarf",
            zhName: "正规桑蚕丝围巾（无侵权商标）",
            keywords: ["丝绸", "真丝", "围巾", "桑蚕丝", "silk", "scarf"],
            title: LioSurvivalBridgeText(
                en: "Legitimate Mulberry Silk Scarf",
                zh: "正规桑蚕丝围巾",
                fr: "Foulard en soie de mûrier (authentique)",
                ja: "正規シルク（桑蚕糸）スカーフ",
                ru: "Шарф из натурального шёлка (легальный)",
                es: "Pañuelo de seda de morera legítimo",
                ko: "정품 뽕나무 실크 스카프",
                de: "Echter Maulbeerseiden-Schal"
            ),
            retailMinCNY: 120,
            retailMaxCNY: 380,
            wholesaleMinCNY: 70,
            wholesaleMaxCNY: 180,
            qualityCheckpoints: LioSurvivalBridgeText(
                en: "Check sewn care label for 100% Mulberry Silk (100% 桑蚕丝) and maker name; zero branded knockoffs.",
                zh: "查水洗标「100% 桑蚕丝」与正规厂名厂址，拒绝任何仿冒大牌印花。",
                fr: "Vérifie l’étiquette « 100% 桑蚕丝 » et le fabricant ; refuse toute imitation de marque.",
                ja: "タグの「100% 桑蚕丝」表記と正規メーカー名を確認し、模倣柄は避けてください。",
                ru: "Проверь ярлык «100% 桑蚕丝» и производителя; избегай копий брендов.",
                es: "Revisa la etiqueta «100% 桑蚕丝» y el fabricante; evita imitaciones de marca.",
                ko: "라벨의 ‘100% 桑蚕丝’ 표기와 제조사 정보를 확인하고 브랜드 모조품은 피하세요.",
                de: "Prüfe das Etikett „100% 桑蚕丝“ und Herstellerangaben; keine Marken-Imitate kaufen."
            ),
            bargainCardZH: "您好，请问这款正规桑蚕丝围巾如果买两件，实价最低可以多少？能开正规凭证或发票吗？谢谢！"
        ),
        LioTradeBargainAnchor(
            id: "porcelain_tea_set",
            zhName: "景德镇手工陶瓷旅行茶具",
            keywords: ["陶瓷", "茶具", "瓷器", "盖碗", "茶杯", "tea set", "porcelain", "ceramic"],
            title: LioSurvivalBridgeText(
                en: "Jingdezhen Ceramic Travel Tea Set",
                zh: "景德镇陶瓷旅行茶具",
                fr: "Service à thé de voyage en porcelaine",
                ja: "景徳鎮 携帯用磁器茶器セット",
                ru: "Дорожный фарфоровый чайный набор",
                es: "Juego de té de porcelana de viaje",
                ko: "징더전 도자기 여행용 다기 세트",
                de: "Jingdezhen-Porzellan-Reiseteeset"
            ),
            retailMinCNY: 150,
            retailMaxCNY: 480,
            wholesaleMinCNY: 80,
            wholesaleMaxCNY: 240,
            qualityCheckpoints: LioSurvivalBridgeText(
                en: "Inspect glaze for cracks, test spout pour, and confirm foam-padded travel box packaging.",
                zh: "检查釉面无气泡裂纹、壶嘴断水利落，并确认防震气泡膜打包。",
                fr: "Vérifie l’émail sans fissure et l’emballage antichoc de voyage.",
                ja: "釉薬のひび割れや注ぎ口、持ち帰り用の緩衝材梱包を確認してください。",
                ru: "Проверь глазурь на трещины и наличие ударопрочной упаковки.",
                es: "Comprueba el esmalte sin grietas y el estuche acolchado para viaje.",
                ko: "유약 균열 여부와 여행용 완충 포장이 포함되어 있는지 확인하세요.",
                de: "Prüfe Glasur auf Risse und achte auf bruchsichere Reiseverpackung."
            ),
            bargainCardZH: "您好，这套旅行茶具含防震包装的话，请问诚心买一套最低实价是多少？谢谢！"
        ),
        LioTradeBargainAnchor(
            id: "loose_leaf_tea",
            zhName: "正规产地茶叶（50g–100g 密封罐装）",
            keywords: ["茶叶", "龙井", "普洱", "铁观音", "乌龙", "绿茶", "tea", "longjing", "oolong"],
            title: LioSurvivalBridgeText(
                en: "Regional Loose-Leaf Tea (50g–100g Tin)",
                zh: "正规产地茶叶（50g–100g 罐装）",
                fr: "Thé en feuilles régional (boîte 50–100 g)",
                ja: "中国産地茶葉（50〜100g 正規缶）",
                ru: "Листовой чай регионального происхождения (50–100 г)",
                es: "Té en hojas regional (lata de 50–100 g)",
                ko: "중국 산지 잎차 (50~100g 정품 캔)",
                de: "Regionaler loser Tee (50–100 g Dose)"
            ),
            retailMinCNY: 80,
            retailMaxCNY: 260,
            wholesaleMinCNY: 45,
            wholesaleMaxCNY: 140,
            qualityCheckpoints: LioSurvivalBridgeText(
                en: "Confirm unit weight (50g / 500g) and seal date before weighing; avoid unpriced vintage tea.",
                zh: "先问清按「50克 / 500克」计价与生产日期，避开不明标价的“天价老茶”。",
                fr: "Confirme l’unité de poids (50 g / 500 g) et la date avant la pesée.",
                ja: "計量前に必ず単位（50g／500g）と製造日・密封状態を確認してください。",
                ru: "Перед взвешиванием уточняй единицу цены (50 г или 500 г) и дату фасовки.",
                es: "Confirma siempre el precio por peso (50 g / 500 g) y la fecha antes de pesar.",
                ko: "계량 전에 반드시 50g/500g 기준 가격과 제조일·밀봉 여부를 확인하세요.",
                de: "Vor dem Abwiegen immer Gewichtseinheit (50 g / 500 g) und Abfülldatum klären."
            ),
            bargainCardZH: "您好，请先告诉我这款茶叶每五十克的明确单价和生产日期，我先买一小罐试试。谢谢！"
        ),
        LioTradeBargainAnchor(
            id: "ccc_electronics_accessory",
            zhName: "3C 认证正规数码配件",
            keywords: ["充电器", "数据线", "氮化镓", "充电宝", "3c", "ccc", "charger", "cable", "powerbank"],
            title: LioSurvivalBridgeText(
                en: "3C-Certified Compliant Electronics Accessory",
                zh: "3C 认证正规数码配件",
                fr: "Accessoire électronique certifié 3C",
                ja: "3C認証 正規デジタルアクセサリ",
                ru: "Сертифицированный аксессуар 3C",
                es: "Accesorio electrónico certificado 3C",
                ko: "3C 인증 정품 디지털 액세서리",
                de: "3C-zertifiziertes Elektronikzubehör"
            ),
            retailMinCNY: 59,
            retailMaxCNY: 199,
            wholesaleMinCNY: 30,
            wholesaleMaxCNY: 110,
            qualityCheckpoints: LioSurvivalBridgeText(
                en: "Verify crisp CCC (3C) mark on body & box (power banks ≤100Wh for domestic flights); zero fakes.",
                zh: "机身与包装须有清晰 CCC（3C）标志；充电宝国内登机须 ≤100Wh，严禁仿牌配件。",
                fr: "Vérifie le marquage CCC (3C) net sur l’appareil (≤100 Wh en vol intérieur) ; zéro contrefaçon.",
                ja: "本体と箱の鮮明なCCC（3C）マークを確認（モバイルバッテリーは100Wh以下）。模倣品不可。",
                ru: "Проверь чёткую маркировку CCC (3C) на корпусе (пауэрбанк ≤100 Вт·ч); без подделок.",
                es: "Verifica marca CCC (3C) clara en carcasa y caja (baterías ≤100 Wh en vuelos internos).",
                ko: "본체와 박스의 선명한 CCC(3C) 마크를 확인하세요(보조배터리 국내선 100Wh 이하).",
                de: "Deutliches CCC-(3C)-Zeichen prüfen (Powerbanks ≤100 Wh auf Inlandsflügen); keine Fälschungen."
            ),
            bargainCardZH: "您好，我要正规品牌带清晰 3C 认证标志的配件，请给我标注含税实价。谢谢！"
        ),
        LioTradeBargainAnchor(
            id: "unbranded_canvas_luggage",
            zhName: "正规无标/国货箱包与文创袋",
            keywords: ["帆布包", "行李箱", "登机箱", "双肩包", "文创", "luggage", "suitcase", "backpack", "tote"],
            title: LioSurvivalBridgeText(
                en: "Unbranded / Local-Brand Carry-On & Canvas Bag",
                zh: "正规无标/国货箱包与文创袋",
                fr: "Valise cabine / sac toile sans contrefaçon",
                ja: "ノーブランド・中国正規ブランドのバッグ／スーツケース",
                ru: "Чемодан или холщовая сумка локального бренда",
                es: "Maleta de cabina o bolso de marca local legítima",
                ko: "노브랜드·로컬 정품 캐리어 및 캔버스백",
                de: "Markenfreier oder lokaler Kabinenkoffer / Beutel"
            ),
            retailMinCNY: 180,
            retailMaxCNY: 520,
            wholesaleMinCNY: 95,
            wholesaleMaxCNY: 290,
            qualityCheckpoints: LioSurvivalBridgeText(
                en: "Pick unbranded or legitimate local labels only; inspect zippers, TSA lock, and caster wheels.",
                zh: "只选无侵权商标的国货或无标实用箱包，检查拉链顺滑度与万向轮质保。",
                fr: "Choisis uniquement des marques locales légitimes ou sans logo ; teste fermetures et roulettes.",
                ja: "知的財産権を侵害しない無地・正規ブランドのみ選び、ジッパーと車輪を確認。",
                ru: "Выбирай только модели без чужих логотипов; проверь молнии и колёсики.",
                es: "Elige solo marcas locales legítimas o sin logotipo; revisa cremalleras y ruedas.",
                ko: "타사 로고 도용 없는 로컬 정품·무지 제품만 고르고 지퍼·바퀴를 점검하세요.",
                de: "Nur markenfreie oder legale lokale Produkte wählen; Reißverschlüsse und Rollen testen."
            ),
            bargainCardZH: "您好，我只要正规无标或自有品牌箱包，请报一个直接成交的实价并附保修凭证。谢谢！"
        ),
    ]

    // MARK: - Offline Sample Snippets

    public static let sampleTableQROCR = "桌号 A12 | 堂食 / 外带 | 口味：免辣 少冰 少糖 不要香菜 | 选好了 -> 提交订单 -> 结账 开发票"
    public static let sampleMenuOCR = "宫保鸡丁（花生米、生抽酱油）\n蚝油生菜\n芝麻酱拌面（小麦面粉、香油）"
    public static let sampleOTCOCR = "乙类非处方药 OTC\n批准文号：国药准字H10900089\n生产日期：2026-01-10\n产品批号：260110A\n有效期至：2028-12-31\n条形码：6901234567892\n外用 / 密封保存，阴凉干燥处"
    public static let sampleTradeOCR = "杭州正规桑蚕丝围巾 景德镇旅行茶具"

    // MARK: - Deterministic Pure-Local Analyzers (NFKC + Cf-stripped)

    public static func matchTableQRTerms(in ocrText: String) -> LioTableQRMatchResult {
        if LioSurvivalBridgeComplianceGuard.containsOCRPersonalPII(ocrText) {
            return LioTableQRMatchResult(matchedControls: [], rejectedForPII: true)
        }
        let normalized = LioSurvivalBridgeComplianceGuard.normalizeForSecurityScan(ocrText)
        let matched = tableQRGlossary.filter { item in
            item.aliasesZH.contains { alias in normalized.contains(alias) }
        }
        return LioTableQRMatchResult(matchedControls: matched, rejectedForPII: false)
    }

    internal static func travelerSummary(
        allergenRawKeys: [String],
        dietary: [LioSurvivalDietaryPreference],
        language: LioLanguage
    ) -> String {
        let allergens = allergenRawKeys.compactMap(LioFoodAllergen.init(rawValue:))
        var parts: [String] = []
        if !allergens.isEmpty {
            let names = allergens.map { $0.title(language) }.joined(separator: language == .chinese ? "、" : ", ")
            parts.append(
                language.pick(
                    en: "Allergies: \(names)",
                    zh: "过敏项：\(names)",
                    fr: "Allergies : \(names)",
                    ja: "アレルギー：\(names)",
                    ru: "Аллергии: \(names)",
                    es: "Alergias: \(names)",
                    ko: "알레르기: \(names)",
                    de: "Allergien: \(names)"
                )
            )
        }
        if !dietary.isEmpty {
            let names = dietary.map { $0.title(language) }.joined(separator: language == .chinese ? "、" : ", ")
            parts.append(
                language.pick(
                    en: "Preferences: \(names)",
                    zh: "忌口要求：\(names)",
                    fr: "Préférences : \(names)",
                    ja: "食事希望：\(names)",
                    ru: "Пожелания: \(names)",
                    es: "Preferencias: \(names)",
                    ko: "식사 요청: \(names)",
                    de: "Hinweise: \(names)"
                )
            )
        }
        return parts.joined(separator: " · ")
    }

    /// Builds a strictly pure Simplified Chinese BrightFace allergen & dietary ordering card
    /// with exact single thank-you (`谢谢` count == 1) and explicit cross-contamination clause.
    internal static func buildBrightFaceAllergenCard(
        allergens: Set<LioFoodAllergen>,
        dietary: Set<LioSurvivalDietaryPreference>,
        language: LioLanguage
    ) -> LioBrightFaceAllergenCard? {
        let orderedAllergens = LioFoodAllergen.allCases.filter { allergens.contains($0) }
        let orderedDietary = LioSurvivalDietaryPreference.allCases.filter { dietary.contains($0) }
        guard !orderedAllergens.isEmpty || !orderedDietary.isEmpty else { return nil }

        let ruleByAllergen = Dictionary(uniqueKeysWithValues: allergenRules.map { ($0.allergen, $0) })
        let mainZH: String
        var detailsZH: [String] = []

        if !orderedAllergens.isEmpty {
            let namesZH = orderedAllergens.map { ruleByAllergen[$0]?.zhCardLabel ?? $0.chinese }.joined(separator: "、")
            mainZH = "您好，我们这桌有人对\(namesZH)严重过敏。"
            detailsZH.append("请千万不要放上述食材，包括调料、酱汁、高汤和烹饪用油。")
        } else {
            mainZH = "您好，请按以下忌口帮我们准备餐食："
        }

        if !orderedDietary.isEmpty {
            let clauses = orderedDietary.map(\.staffClauseZH).joined(separator: "；")
            detailsZH.append("饮食要求：\(clauses)。")
        }

        detailsZH.append("请尽量避免共用炒锅、油锅与餐具；如无法确认或存在交叉污染风险，请提前告诉我们。谢谢！")

        let allLines = [mainZH] + detailsZH
        let brightFaceZH = allLines.joined(separator: "\n")
        let thankYouCount = brightFaceZH.components(separatedBy: "谢谢").count - 1
        let rawKeys = orderedAllergens.map(\.rawValue)

        return LioBrightFaceAllergenCard(
            mainZH: mainZH,
            detailsZH: detailsZH,
            brightFaceZH: brightFaceZH,
            thankYouCount: thankYouCount,
            allergenRawKeys: rawKeys,
            dietary: orderedDietary,
            travelerSummary: travelerSummary(allergenRawKeys: rawKeys, dietary: orderedDietary, language: language),
            crossContaminationDisclaimer: LioSurvivalBridgeCopy.crossContaminationDisclaimer(language),
            allergenGuarantee: false
        )
    }

    public static func analyzeMenuIngredients(ocrText: String, language: LioLanguage) -> LioMenuLensResult {
        if LioSurvivalBridgeComplianceGuard.containsOCRPersonalPII(ocrText) {
            return LioMenuLensResult(
                matches: [],
                crossContaminationDisclaimer: LioSurvivalBridgeCopy.crossContaminationDisclaimer(language),
                allergenGuarantee: false,
                blockedForPII: true
            )
        }
        let normalized = LioSurvivalBridgeComplianceGuard.normalizeForSecurityScan(ocrText)
        let lowered = normalized.lowercased()
        var matches: [LioMenuAllergenMatch] = []
        for rule in allergenRules {
            var direct = rule.directZH.filter { normalized.contains($0) }
            direct.append(contentsOf: rule.directEN.filter { lowered.contains($0) })
            let hidden = rule.hiddenSauceZH.filter { normalized.contains($0) }
            if !direct.isEmpty || !hidden.isEmpty {
                let localizedNames = LioSurvivalBridgeText(
                    en: rule.allergen.title(.english),
                    zh: rule.allergen.title(.chinese),
                    fr: rule.allergen.title(.french),
                    ja: rule.allergen.title(.japanese),
                    ru: rule.allergen.title(.russian),
                    es: rule.allergen.title(.spanish),
                    ko: rule.allergen.title(.korean),
                    de: rule.allergen.title(.german)
                )
                matches.append(
                    LioMenuAllergenMatch(
                        id: rule.allergen.rawValue,
                        gb7718Code: rule.gb7718Code,
                        name: localizedNames,
                        nameZH: rule.zhCardLabel,
                        directMatches: direct,
                        hiddenSauceMatches: hidden,
                        hiddenSauceNote: rule.hiddenSauceNote
                    )
                )
            }
        }
        return LioMenuLensResult(
            matches: matches,
            crossContaminationDisclaimer: LioSurvivalBridgeCopy.crossContaminationDisclaimer(language),
            allergenGuarantee: false,
            blockedForPII: false
        )
    }

    private static func extractMatches(_ regex: NSRegularExpression, in text: String, compactWhitespace: Bool = false) -> [String] {
        let ns = text as NSString
        let hits = regex.matches(in: text, options: [], range: NSRange(location: 0, length: ns.length))
        var seen = Set<String>()
        var ordered: [String] = []
        for hit in hits {
            var token = ns.substring(with: hit.range).trimmingCharacters(in: .whitespacesAndNewlines)
            if compactWhitespace {
                token = token.components(separatedBy: .whitespacesAndNewlines).joined()
            }
            if !token.isEmpty, seen.insert(token).inserted {
                ordered.append(token)
            }
        }
        return ordered
    }

    public static func analyzeOTCPackaging(ocrText: String, language: LioLanguage) -> LioOTCLensResult {
        let warningZH = LioSurvivalBridgeCopy.otcNonClinicalWarningZH
        let warningLoc = LioSurvivalBridgeCopy.otcNonClinicalWarning(language)
        let cardZH = LioSurvivalBridgeCopy.otcPharmacistCardZH
        let cardThanks = cardZH.components(separatedBy: "谢谢").count - 1

        if LioSurvivalBridgeComplianceGuard.containsOCRPersonalPII(ocrText) {
            return LioOTCLensResult(
                sections: [],
                physicalMarkHits: [],
                nmpaApprovalCodes: [],
                pharmacistCardZH: cardZH,
                pharmacistCardThankYouCount: cardThanks,
                nonClinicalWarningZH: warningZH,
                nonClinicalWarning: warningLoc,
                pharmacistVerificationRequired: true,
                isPhysicalMarkScanOnly: true,
                isClinicalDiagnosis: false,
                isDosageAdvice: false,
                blockedForClinicalRedline: false,
                blockedForPII: true
            )
        }
        if LioSurvivalBridgeComplianceGuard.containsOTCClinicalRedline(ocrText) {
            return LioOTCLensResult(
                sections: [],
                physicalMarkHits: [],
                nmpaApprovalCodes: [],
                pharmacistCardZH: cardZH,
                pharmacistCardThankYouCount: cardThanks,
                nonClinicalWarningZH: warningZH,
                nonClinicalWarning: warningLoc,
                pharmacistVerificationRequired: true,
                isPhysicalMarkScanOnly: true,
                isClinicalDiagnosis: false,
                isDosageAdvice: false,
                blockedForClinicalRedline: true,
                blockedForPII: false
            )
        }
        let normalized = LioSurvivalBridgeComplianceGuard.normalizeForSecurityScan(ocrText)

        var badgeMarks: [String] = []
        if normalized.contains("甲类非处方药") {
            badgeMarks.append("甲类非处方药（红标 OTC）")
        }
        if normalized.contains("乙类非处方药") {
            badgeMarks.append("乙类非处方药（绿标 OTC）")
        }
        if badgeMarks.isEmpty {
            let fullRange = NSRange(normalized.startIndex..<normalized.endIndex, in: normalized)
            if normalized.contains("非处方药") || otcWordRegex.firstMatch(in: normalized, options: [], range: fullRange) != nil {
                badgeMarks.append("非处方药（OTC）")
            }
        }

        let nmpaCodes = extractMatches(otcNMPACodeExtractRegex, in: normalized, compactWhitespace: true)

        var batchExpiryMarks: [String] = []
        var seenBatch = Set<String>()
        let candidateBatchMarks = extractMatches(otcMfgDateExtractRegex, in: normalized)
            + extractMatches(otcBatchExtractRegex, in: normalized)
            + extractMatches(otcExpiryExtractRegex, in: normalized)
            + ["密封保存", "避光", "阴凉干燥处"].filter { normalized.contains($0) }
        for mark in candidateBatchMarks where seenBatch.insert(mark).inserted {
            batchExpiryMarks.append(mark)
        }

        let fullNormalizedRange = NSRange(normalized.startIndex..<normalized.endIndex, in: normalized)
        let hasDoNotSwallow = otcNegatedOralRegex.firstMatch(in: normalized, options: [], range: fullNormalizedRange) != nil
        let hasNegatedExternal = otcNegatedExternalRegex.firstMatch(in: normalized, options: [], range: fullNormalizedRange) != nil
        let oralScrubbed = otcNegatedOralRegex.stringByReplacingMatches(
            in: normalized,
            options: [],
            range: fullNormalizedRange,
            withTemplate: " "
        )
        let externalScrubbed = otcNegatedExternalRegex.stringByReplacingMatches(
            in: normalized,
            options: [],
            range: fullNormalizedRange,
            withTemplate: " "
        )
        // Fail-safe: any negated-oral warning on the box strictly suppresses positive `口服`.
        let hasPositiveOral = !hasDoNotSwallow && oralScrubbed.contains("口服")
        let hasPositiveExternal = !hasNegatedExternal && externalScrubbed.contains("外用")

        var routeMarks: [String] = []
        if hasDoNotSwallow {
            routeMarks.append("严禁口服")
        }
        if hasPositiveExternal {
            routeMarks.append("外用")
        }
        if hasPositiveOral {
            routeMarks.append("口服")
        }

        let marksByID: [String: [String]] = [
            "otc_badge": badgeMarks,
            "approval_number": nmpaCodes,
            "batch_expiry": batchExpiryMarks,
            "physical_route_mark": routeMarks,
        ]
        let sections: [LioOTCPhysicalMarkSection] = otcFieldRules.compactMap { rule in
            guard let marks = marksByID[rule.id], !marks.isEmpty else { return nil }
            return LioOTCPhysicalMarkSection(id: rule.id, label: rule.label, matchedMarks: marks)
        }
        let physicalMarkHits: [LioOTCPhysicalMarkHit] = otcPhysicalPackagingMarks.compactMap { entry in
            let isMatched: Bool
            switch entry.zh {
            case "严禁口服":
                isMatched = hasDoNotSwallow
            case "口服":
                isMatched = hasPositiveOral
            case "外用":
                isMatched = hasPositiveExternal
            default:
                isMatched = normalized.contains(entry.zh)
            }
            return isMatched
                ? LioOTCPhysicalMarkHit(zh: entry.zh, enLiteral: entry.localized.en, localized: entry.localized)
                : nil
        }
        return LioOTCLensResult(
            sections: sections,
            physicalMarkHits: physicalMarkHits,
            nmpaApprovalCodes: nmpaCodes,
            pharmacistCardZH: cardZH,
            pharmacistCardThankYouCount: cardThanks,
            nonClinicalWarningZH: warningZH,
            nonClinicalWarning: warningLoc,
            pharmacistVerificationRequired: true,
            isPhysicalMarkScanOnly: true,
            isClinicalDiagnosis: false,
            isDosageAdvice: false,
            blockedForClinicalRedline: false,
            blockedForPII: false
        )
    }

    public static func analyzeTradeBargainAnchor(inputText: String, language: LioLanguage) -> LioTradeLensResult {
        let disclaimer = LioSurvivalBridgeCopy.tradeAnchorDisclaimer(language)
        if LioSurvivalBridgeComplianceGuard.containsOCRPersonalPII(inputText) {
            return LioTradeLensResult(
                anchors: [],
                matchedDirectly: false,
                counterfeitBlocked: false,
                kickbackBlocked: false,
                blockedForPII: true,
                disclaimer: disclaimer
            )
        }
        if LioSurvivalBridgeComplianceGuard.containsCounterfeitTerm(inputText) {
            return LioTradeLensResult(
                anchors: [],
                matchedDirectly: false,
                counterfeitBlocked: true,
                kickbackBlocked: false,
                blockedForPII: false,
                disclaimer: disclaimer
            )
        }
        if LioSurvivalBridgeComplianceGuard.containsGuideCommissionTerm(inputText) {
            return LioTradeLensResult(
                anchors: [],
                matchedDirectly: false,
                counterfeitBlocked: false,
                kickbackBlocked: true,
                blockedForPII: false,
                disclaimer: disclaimer
            )
        }
        let normalized = LioSurvivalBridgeComplianceGuard.normalizeForSecurityScan(inputText)
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let lowered = normalized.lowercased()
        let matched = normalized.isEmpty ? [] : tradeBargainAnchors.filter { anchor in
            anchor.keywords.contains { kw in normalized.contains(kw) || lowered.contains(kw) }
        }
        return LioTradeLensResult(
            anchors: matched.isEmpty ? tradeBargainAnchors : matched,
            matchedDirectly: !matched.isEmpty,
            counterfeitBlocked: false,
            kickbackBlocked: false,
            blockedForPII: false,
            disclaimer: disclaimer
        )
    }
}
