import Foundation

/// On-device category selector for Shop with Lio.
/// Compliance: none of these categories authenticate items or estimate resale/market value.
enum LioShopCategory: String, CaseIterable, Identifiable, Sendable {
    case general
    case electronics
    case craftTeaJade
    case luxury

    var id: String { rawValue }

    var isAuthenticityRestricted: Bool {
        switch self {
        case .craftTeaJade, .luxury: true
        case .general, .electronics: false
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .general:
            switch language {
            case .english: "General item"
            case .chinese: "日用百货"
            case .french: "Article courant"
            case .japanese: "日用品"
            case .russian: "Обычный товар"
            case .spanish: "Artículo general"
            case .korean: "일반 상품"
            case .german: "Allgemeiner Artikel"
            }
        case .electronics:
            switch language {
            case .english: "Electronics"
            case .chinese: "数码电器"
            case .french: "Électronique"
            case .japanese: "家電・デジタル"
            case .russian: "Электроника"
            case .spanish: "Electrónica"
            case .korean: "전자제품"
            case .german: "Elektronik"
            }
        case .craftTeaJade:
            switch language {
            case .english: "Crafts, tea & jade"
            case .chinese: "工艺品 / 茶叶 / 玉石"
            case .french: "Artisanat, thé et jade"
            case .japanese: "工芸品・お茶・翡翠"
            case .russian: "Ремёсла, чай и нефрит"
            case .spanish: "Artesanía, té y jade"
            case .korean: "공예품·차·옥"
            case .german: "Kunsthandwerk, Tee & Jade"
            }
        case .luxury:
            switch language {
            case .english: "Luxury goods"
            case .chinese: "奢侈品"
            case .french: "Articles de luxe"
            case .japanese: "ブランド品"
            case .russian: "Люксовые товары"
            case .spanish: "Artículos de lujo"
            case .korean: "명품"
            case .german: "Luxusartikel"
            }
        }
    }

    /// Objective material, label, and documentation checkpoints only.
    /// Never judges authenticity or quotes an appraisal value from a photo.
    func objectiveCheckpoints(_ language: LioLanguage) -> [String] {
        switch self {
        case .craftTeaJade:
            switch language {
            case .english:
                return [
                    "Ask to see material, grade, and origin labels printed on the packaging.",
                    "Check net weight, production date, and batch details for tea or packaged items.",
                    "Check whether an official invoice, tax notice, and written return terms are provided.",
                    "Lio cannot authenticate items or estimate value from photos.",
                ]
            case .chinese:
                return [
                    "请查看包装上的材质、等级、产地与执行标准标签。",
                    "茶叶或预包装商品请确认净含量、生产日期及批次信息。",
                    "确认是否提供官方小票或正规发票、税费说明及书面退换规则。",
                    "Lio 无法凭图片判断真伪或给出估价。",
                ]
            case .french:
                return [
                    "Demandez à voir les étiquettes de matière, de catégorie et d’origine sur l’emballage.",
                    "Vérifiez le poids net, la date de fabrication et le numéro de lot pour le thé ou les produits emballés.",
                    "Vérifiez si une facture officielle, une mention fiscale et des conditions de retour écrites sont fournies.",
                    "Lio ne peut ni vérifier l’authenticité ni estimer la valeur d’un article à partir de photos.",
                ]
            case .japanese:
                return [
                    "包装に記載された素材・等級・産地・基準ラベルを確認してください。",
                    "茶葉や包装品は内容量・製造日・ロット表記を確認してください。",
                    "公式レシートや領収書、税金の案内、書面の返品条件があるか確認してください。",
                    "Lio は写真から真贋の判定や価格の査定を行うことはできません。",
                ]
            case .russian:
                return [
                    "Попросите показать маркировку материала, сорта и происхождения на упаковке.",
                    "Для чая и фасованных товаров проверьте массу нетто, дату производства и партию.",
                    "Уточните, выдаются ли официальный чек или счёт, данные о налоге и письменные условия возврата.",
                    "Lio не определяет подлинность и не оценивает стоимость товаров по фото.",
                ]
            case .spanish:
                return [
                    "Pide ver las etiquetas de material, categoría y origen impresas en el envase.",
                    "Revisa el peso neto, la fecha de elaboración y el lote en tés o productos envasados.",
                    "Comprueba si entregan factura oficial, aviso de impuestos y condiciones de devolución por escrito.",
                    "Lio no puede autenticar artículos ni estimar su valor a partir de fotos.",
                ]
            case .korean:
                return [
                    "포장에 적힌 소재, 등급, 산지, 기준 라벨을 확인해 달라고 요청하세요.",
                    "차나 포장 상품은 순중량, 제조일, 로트 정보를 확인하세요.",
                    "공식 영수증이나 세금계산서, 세금 안내, 서면 반품 규정이 제공되는지 확인하세요.",
                    "Lio는 사진만으로 진위 여부를 판별하거나 가치를 산정할 수 없습니다.",
                ]
            case .german:
                return [
                    "Lass dir Material-, Qualitäts- und Herkunftsangaben auf der Verpackung zeigen.",
                    "Prüfe bei Tee oder verpackten Waren Nettogewicht, Herstellungsdatum und Chargenangaben.",
                    "Frage nach einer offiziellen Rechnung, Steuerhinweisen und schriftlichen Rückgaberegeln.",
                    "Lio kann Artikel anhand von Fotos weder auf Echtheit prüfen noch bewerten.",
                ]
            }
        case .luxury:
            switch language {
            case .english:
                return [
                    "Confirm the exact model code, size, material label, and included accessories in store.",
                    "Ask whether the item includes an official sales slip, tax-refund form, and global warranty card.",
                    "Check care labels, sealing tags, and written return or exchange limits before paying.",
                    "Lio cannot authenticate luxury goods or estimate value from photos.",
                ]
            case .chinese:
                return [
                    "现场核对款式编码、尺寸、材质标牌与随附配件清单。",
                    "询问是否附带官方小票或发票、退税单据及国际保修卡。",
                    "付款前查看洗护标牌、封签及书面退换货限制。",
                    "Lio 无法凭图片判断奢侈品真伪或给出估价。",
                ]
            case .french:
                return [
                    "Confirmez en magasin le code modèle exact, la taille, l’étiquette matière et les accessoires fournis.",
                    "Demandez si un ticket officiel, un formulaire de détaxe et une carte de garantie internationale sont inclus.",
                    "Vérifiez les étiquettes d’entretien, scellés et conditions écrites de retour ou d’échange avant de payer.",
                    "Lio ne peut ni vérifier l’authenticité d’articles de luxe ni estimer leur valeur à partir de photos.",
                ]
            case .japanese:
                return [
                    "店頭で型番、サイズ、素材タグ、付属品一覧を確認してください。",
                    "公式レシートや領収書、免税手続き書類、国際保証書が付くか確認してください。",
                    "支払い前に洗濯表示、封印タグ、書面の返品・交換条件を確認してください。",
                    "Lio は写真からブランド品の真贋判定や価格の査定を行うことはできません。",
                ]
            case .russian:
                return [
                    "Сверьте в магазине точный код модели, размер, бирку материала и комплект аксессуаров.",
                    "Уточните, прилагаются ли официальный чек, форма возврата налога и международный гарантийный талон.",
                    "Перед оплатой проверьте бирки ухода, пломбы и письменные условия возврата или обмена.",
                    "Lio не определяет подлинность люксовых товаров и не оценивает их стоимость по фото.",
                ]
            case .spanish:
                return [
                    "Confirma en la tienda el código exacto del modelo, la talla, la etiqueta de material y los accesorios incluidos.",
                    "Pregunta si incluye comprobante oficial, formulario de devolución de impuestos y tarjeta de garantía internacional.",
                    "Revisa las etiquetas de cuidado, los precintos y los plazos escritos de cambio o devolución antes de pagar.",
                    "Lio no puede autenticar artículos de lujo ni estimar su valor a partir de fotos.",
                ]
            case .korean:
                return [
                    "매장에서 정확한 모델 코드, 사이즈, 소재 라벨, 동봉 구성품을 확인하세요.",
                    "공식 영수증, 택스 리펀드 서류, 국제 보증서가 포함되는지 문의하세요.",
                    "결제 전에 취급 라벨, 봉인 태그, 서면 교환·환불 조건을 확인하세요.",
                    "Lio는 사진만으로 명품의 진위 여부를 판별하거나 가치를 산정할 수 없습니다.",
                ]
            case .german:
                return [
                    "Prüfe im Geschäft den genauen Modellcode, die Größe, das Materialetikett und das mitgelieferte Zubehör.",
                    "Frage, ob ein offizieller Kaufbeleg, ein Steuerrückerstattungsformular und eine internationale Garantiekarte enthalten sind.",
                    "Prüfe vor dem Bezahlen Pflegeetiketten, Siegel und schriftliche Rückgabe- oder Umtauschfristen.",
                    "Lio kann Luxusartikel anhand von Fotos weder auf Echtheit prüfen noch bewerten.",
                ]
            }
        case .electronics:
            switch language {
            case .english:
                return [
                    "Confirm regional edition, voltage or plug type, storage capacity, and included cable or adapter.",
                    "Ask whether international warranty applies in your home country.",
                ]
            case .chinese:
                return [
                    "核对地区版本、电压或插头规格、容量及随盒配件。",
                    "确认在你常住国家或地区是否支持国际保修。",
                ]
            case .french:
                return [
                    "Confirmez la version régionale, la tension ou le type de prise, la capacité et les câbles ou adaptateurs inclus.",
                    "Demandez si la garantie internationale s’applique dans votre pays de résidence.",
                ]
            case .japanese:
                return [
                    "地域仕様、電圧・プラグ形状、容量、同梱ケーブルやアダプターを確認してください。",
                    "お住まいの国や地域で国際保証が適用されるか確認してください。",
                ]
            case .russian:
                return [
                    "Уточните региональную версию, напряжение и тип вилки, объём памяти и входящие кабели или адаптер.",
                    "Спросите, действует ли международная гарантия в вашей стране.",
                ]
            case .spanish:
                return [
                    "Confirma la edición regional, el voltaje o tipo de enchufe, la capacidad y los cables o adaptadores incluidos.",
                    "Pregunta si la garantía internacional aplica en tu país de residencia.",
                ]
            case .korean:
                return [
                    "지역 버전, 전압 및 플러그 규격, 용량, 동봉 케이블·어댑터를 확인하세요.",
                    "거주 국가나 지역에서 국제 보증이 적용되는지 문의하세요.",
                ]
            case .german:
                return [
                    "Prüfe Regionalversion, Spannung bzw. Steckertyp, Speicherkapazität sowie mitgelieferte Kabel oder Adapter.",
                    "Frage nach, ob die internationale Garantie in deinem Heimatland gilt.",
                ]
            }
        case .general:
            return []
        }
    }
}

enum LioShopSpecKey: String, CaseIterable, Identifiable, Sendable {
    case brand
    case model
    case variant
    case capacity
    case accessories

    var id: String { rawValue }

    /// All four fields must be filled AND explicitly marked `.matched` before `.sameSpecCandidate` is allowed.
    static let requiredForSameSpec: [LioShopSpecKey] = [.brand, .model, .variant, .capacity]

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .brand:
            switch language {
            case .english: "Brand"
            case .chinese: "品牌"
            case .french: "Marque"
            case .japanese: "ブランド"
            case .russian: "Бренд"
            case .spanish: "Marca"
            case .korean: "브랜드"
            case .german: "Marke"
            }
        case .model:
            switch language {
            case .english: "Model / SKU"
            case .chinese: "型号 / 货号"
            case .french: "Modèle / Réf."
            case .japanese: "型番 / SKU"
            case .russian: "Модель / артикул"
            case .spanish: "Modelo / SKU"
            case .korean: "모델 / 품번"
            case .german: "Modell / Art.-Nr."
            }
        case .variant:
            switch language {
            case .english: "Edition / region"
            case .chinese: "版本 / 地区"
            case .french: "Version / région"
            case .japanese: "仕様 / 地域版"
            case .russian: "Версия / регион"
            case .spanish: "Versión / región"
            case .korean: "버전 / 지역"
            case .german: "Variante / Region"
            }
        case .capacity:
            switch language {
            case .english: "Capacity / quantity"
            case .chinese: "容量 / 数量"
            case .french: "Capacité / quantité"
            case .japanese: "容量 / 数量"
            case .russian: "Объём / количество"
            case .spanish: "Capacidad / cantidad"
            case .korean: "용량 / 수량"
            case .german: "Kapazität / Menge"
            }
        case .accessories:
            switch language {
            case .english: "Accessories"
            case .chinese: "配件"
            case .french: "Accessoires"
            case .japanese: "付属品"
            case .russian: "Аксессуары"
            case .spanish: "Accesorios"
            case .korean: "구성품"
            case .german: "Zubehör"
            }
        }
    }

    func placeholder(_ language: LioLanguage) -> String {
        switch self {
        case .brand:
            switch language {
            case .english: "e.g. Sony"
            case .chinese: "如 索尼 / Sony"
            case .french: "ex. Sony"
            case .japanese: "例：Sony"
            case .russian: "напр., Sony"
            case .spanish: "p. ej., Sony"
            case .korean: "예: Sony"
            case .german: "z. B. Sony"
            }
        case .model:
            switch language {
            case .english: "e.g. WH-1000XM5"
            case .chinese: "如 WH-1000XM5"
            case .french: "ex. WH-1000XM5"
            case .japanese: "例：WH-1000XM5"
            case .russian: "напр., WH-1000XM5"
            case .spanish: "p. ej., WH-1000XM5"
            case .korean: "예: WH-1000XM5"
            case .german: "z. B. WH-1000XM5"
            }
        case .variant:
            switch language {
            case .english: "e.g. Mainland CN edition"
            case .chinese: "如 国行 / 港版"
            case .french: "ex. version Chine continentale"
            case .japanese: "例：中国本土版"
            case .russian: "напр., версия для материкового Китая"
            case .spanish: "p. ej., edición China continental"
            case .korean: "예: 중국 내수판"
            case .german: "z. B. Festlandchina-Version"
            }
        case .capacity:
            switch language {
            case .english: "e.g. 256GB or 100g"
            case .chinese: "如 256GB 或 100g"
            case .french: "ex. 256 Go ou 100 g"
            case .japanese: "例：256GB または 100g"
            case .russian: "напр., 256 ГБ или 100 г"
            case .spanish: "p. ej., 256 GB o 100 g"
            case .korean: "예: 256GB 또는 100g"
            case .german: "z. B. 256 GB oder 100 g"
            }
        case .accessories:
            switch language {
            case .english: "e.g. Charger, case"
            case .chinese: "如 充电器、包装盒"
            case .french: "ex. chargeur, étui"
            case .japanese: "例：充電器、ケース"
            case .russian: "напр., зарядка, футляр"
            case .spanish: "p. ej., cargador, estuche"
            case .korean: "예: 충전기, 케이스"
            case .german: "z. B. Ladegerät, Etui"
            }
        }
    }
}

enum LioShopSpecMatch: Equatable, Sendable, CaseIterable, Identifiable {
    case matched
    case mismatched
    case unknown

    var id: Self { self }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .matched:
            switch language {
            case .english: "Match"
            case .chinese: "一致"
            case .french: "Identique"
            case .japanese: "一致"
            case .russian: "Совпадает"
            case .spanish: "Coincide"
            case .korean: "일치"
            case .german: "Stimmt überein"
            }
        case .mismatched:
            switch language {
            case .english: "Different"
            case .chinese: "不符"
            case .french: "Différent"
            case .japanese: "不一致"
            case .russian: "Отличается"
            case .spanish: "Diferente"
            case .korean: "불일치"
            case .german: "Abweichend"
            }
        case .unknown:
            switch language {
            case .english: "Not confirmed"
            case .chinese: "未确认"
            case .french: "Non confirmé"
            case .japanese: "未確認"
            case .russian: "Не подтверждено"
            case .spanish: "Sin confirmar"
            case .korean: "미확인"
            case .german: "Unbestätigt"
            }
        }
    }
}

enum LioShopTriState: Equatable, Sendable, CaseIterable, Identifiable {
    case yes
    case no
    case unknown

    var id: Self { self }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .yes:
            switch language {
            case .english: "Yes"
            case .chinese: "是"
            case .french: "Oui"
            case .japanese: "はい"
            case .russian: "Да"
            case .spanish: "Sí"
            case .korean: "예"
            case .german: "Ja"
            }
        case .no:
            switch language {
            case .english: "No"
            case .chinese: "否"
            case .french: "Non"
            case .japanese: "いいえ"
            case .russian: "Нет"
            case .spanish: "No"
            case .korean: "아니요"
            case .german: "Nein"
            }
        case .unknown:
            switch language {
            case .english: "Not confirmed"
            case .chinese: "未确认"
            case .french: "Non confirmé"
            case .japanese: "未確認"
            case .russian: "Не подтверждено"
            case .spanish: "Sin confirmar"
            case .korean: "미확인"
            case .german: "Unbestätigt"
            }
        }
    }
}

enum LioShopSubpanel: String, CaseIterable, Identifiable, Sendable {
    case details
    case compare
    case gift

    var id: String { rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .details:
            switch language {
            case .english: "Specs"
            case .chinese: "规格"
            case .french: "Détails"
            case .japanese: "仕様"
            case .russian: "Детали"
            case .spanish: "Detalles"
            case .korean: "사양"
            case .german: "Daten"
            }
        case .compare:
            switch language {
            case .english: "Compare"
            case .chinese: "对照"
            case .french: "Comparer"
            case .japanese: "比較"
            case .russian: "Сравнить"
            case .spanish: "Comparar"
            case .korean: "비교"
            case .german: "Vergleichen"
            }
        case .gift:
            switch language {
            case .english: "Gifts"
            case .chinese: "挑礼物"
            case .french: "Cadeaux"
            case .japanese: "お土産"
            case .russian: "Подарки"
            case .spanish: "Regalos"
            case .korean: "선물"
            case .german: "Geschenke"
            }
        }
    }
}

/// Read-only check between the traveller's departure day and an estimated shipping arrival day.
enum LioShopDepartureCheck: Equatable, Sendable {
    case fitsBeforeDeparture(daysBuffer: Int)
    case arrivesOnDepartureDay
    case afterDeparture(daysLate: Int)
    case arrivalDatePassed
    case missingDepartureDate
    case missingArrivalDate

    var isTimely: Bool {
        if case .fitsBeforeDeparture(let buffer) = self {
            return buffer >= 1
        }
        return false
    }

    static func evaluate(
        departureDay: LioArrivalDay?,
        estimatedArrivalDay: LioArrivalDay?,
        today: LioArrivalDay = LioArrivalDay(date: .now)
    ) -> LioShopDepartureCheck {
        guard let departureDay else { return .missingDepartureDate }
        guard let estimatedArrivalDay else { return .missingArrivalDate }
        if estimatedArrivalDay < today {
            return .arrivalDatePassed
        }
        let deltaDays = Self.calendarDays(from: estimatedArrivalDay, to: departureDay)
        if deltaDays < 0 {
            return .afterDeparture(daysLate: -deltaDays)
        }
        if deltaDays == 0 {
            return .arrivesOnDepartureDay
        }
        return .fitsBeforeDeparture(daysBuffer: deltaDays)
    }

    func message(_ language: LioLanguage) -> String {
        switch self {
        case .fitsBeforeDeparture(let days):
            let forms: LioPluralForms = switch language {
            case .english:
                LioPluralForms(other: "Estimated arrival is {count} day(s) before departure.")
            case .chinese:
                LioPluralForms(other: "预计收货时间比离境早 {count} 天。")
            case .french:
                LioPluralForms(
                    one: "La livraison estimée arrive {count} jour avant votre départ.",
                    other: "La livraison estimée arrive {count} jours avant votre départ."
                )
            case .japanese:
                LioPluralForms(other: "到着予定日は出発の {count} 日前です。")
            case .russian:
                LioPluralForms(
                    one: "Ожидаемая доставка за {count} день до выезда.",
                    few: "Ожидаемая доставка за {count} дня до выезда.",
                    many: "Ожидаемая доставка за {count} дней до выезда.",
                    other: "Ожидаемая доставка за {count} дня до выезда."
                )
            case .spanish:
                LioPluralForms(
                    one: "La llegada estimada es {count} día antes de tu salida.",
                    other: "La llegada estimada es {count} días antes de tu salida."
                )
            case .korean:
                LioPluralForms(other: "예상 도착일이 출국 {count}일 전입니다.")
            case .german:
                LioPluralForms(
                    one: "Die voraussichtliche Ankunft liegt {count} Tag vor deiner Abreise.",
                    other: "Die voraussichtliche Ankunft liegt {count} Tage vor deiner Abreise."
                )
            }
            return LioLocalizer.interpolate(forms.resolve(count: days, for: language), arguments: ["count": "\(days)"])
        case .arrivesOnDepartureDay:
            return switch language {
            case .english:
                "Estimated arrival falls on your departure day — leave extra margin or buy in store."
            case .chinese:
                "预计收货当天就是离境日，时间紧张，请预留缓冲或直接店内确认。"
            case .french:
                "La livraison estimée tombe le jour du départ — prévoyez une marge ou achetez en magasin."
            case .japanese:
                "到着予定日が出発当日です。余裕を持つか、店頭での購入をご検討ください。"
            case .russian:
                "Ожидаемая доставка выпадает на день отъезда — оставьте запас или купите в магазине."
            case .spanish:
                "La llegada estimada coincide con tu día de salida: deja margen o compra en la tienda."
            case .korean:
                "예상 도착일이 출국 당일입니다. 여유를 두거나 매장에서 직접 구매하세요."
            case .german:
                "Die voraussichtliche Ankunft fällt auf deinen Abreisetag – plane Puffer ein oder kaufe im Geschäft."
            }
        case .afterDeparture(let daysLate):
            let forms: LioPluralForms = switch language {
            case .english:
                LioPluralForms(other: "Estimated arrival is {count} day(s) after departure.")
            case .chinese:
                LioPluralForms(other: "预计收货时间晚于离境 {count} 天。")
            case .french:
                LioPluralForms(
                    one: "La livraison estimée arrive {count} jour après votre départ.",
                    other: "La livraison estimée arrive {count} jours après votre départ."
                )
            case .japanese:
                LioPluralForms(other: "到着予定日は出発の {count} 日後です。")
            case .russian:
                LioPluralForms(
                    one: "Ожидаемая доставка через {count} день после отъезда.",
                    few: "Ожидаемая доставка через {count} дня после отъезда.",
                    many: "Ожидаемая доставка через {count} дней после отъезда.",
                    other: "Ожидаемая доставка через {count} дня после отъезда."
                )
            case .spanish:
                LioPluralForms(
                    one: "La llegada estimada es {count} día después de tu salida.",
                    other: "La llegada estimada es {count} días después de tu salida."
                )
            case .korean:
                LioPluralForms(other: "예상 도착일이 출국 {count}일 후입니다.")
            case .german:
                LioPluralForms(
                    one: "Die voraussichtliche Ankunft liegt {count} Tag nach deiner Abreise.",
                    other: "Die voraussichtliche Ankunft liegt {count} Tage nach deiner Abreise."
                )
            }
            return LioLocalizer.interpolate(forms.resolve(count: daysLate, for: language), arguments: ["count": "\(daysLate)"])
        case .arrivalDatePassed:
            return switch language {
            case .english:
                "That estimated arrival date is in the past. Please update it before deciding."
            case .chinese:
                "所选预计收货日期早于今天，请重新确认日期。"
            case .french:
                "Cette date de livraison estimée est passée. Veuillez la mettre à jour avant de décider."
            case .japanese:
                "選んだ到着予定日は過去の日付です。判断前に日付を更新してください。"
            case .russian:
                "Указанная дата доставки уже прошла. Обновите её перед решением."
            case .spanish:
                "Esa fecha de llegada estimada ya pasó. Actualízala antes de decidir."
            case .korean:
                "선택한 예상 도착일이 이미 지났습니다. 결정하기 전에 날짜를 수정해 주세요."
            case .german:
                "Dieses voraussichtliche Ankunftsdatum liegt in der Vergangenheit. Bitte aktualisiere es vor deiner Entscheidung."
            }
        case .missingDepartureDate:
            return switch language {
            case .english:
                "Departure date isn’t set yet — confirm timing manually before ordering online."
            case .chinese:
                "当前未设置离境日期，网购前请自行确认收货时间。"
            case .french:
                "La date de départ n’est pas encore définie — vérifiez le délai manuellement avant de commander en ligne."
            case .japanese:
                "出発日がまだ設定されていません。オンライン注文前に到着時期をご確認ください。"
            case .russian:
                "Дата отъезда ещё не задана — проверьте сроки вручную перед онлайн-заказом."
            case .spanish:
                "La fecha de salida aún no está configurada: confirma el plazo manualmente antes de pedir por internet."
            case .korean:
                "출국 날짜가 설정되지 않았습니다. 온라인 주문 전에 도착 일정을 직접 확인하세요."
            case .german:
                "Kein Abreisedatum festgelegt – prüfe die Lieferzeit vor einer Online-Bestellung selbst."
            }
        case .missingArrivalDate:
            return switch language {
            case .english: "No estimated arrival date entered yet."
            case .chinese: "尚未填写预计收货日期。"
            case .french: "Aucune date de livraison estimée saisie."
            case .japanese: "到着予定日がまだ入力されていません。"
            case .russian: "Ожидаемая дата доставки пока не указана."
            case .spanish: "Aún no se ha indicado una fecha estimada de llegada."
            case .korean: "예상 도착일이 아직 입력되지 않았습니다."
            case .german: "Noch kein voraussichtliches Ankunftsdatum eingegeben."
            }
        }
    }

    private static func calendarDays(from start: LioArrivalDay, to end: LioArrivalDay) -> Int {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(secondsFromGMT: 0) ?? .gmt
        guard let d1 = calendar.date(from: DateComponents(year: start.year, month: start.month, day: start.day)),
              let d2 = calendar.date(from: DateComponents(year: end.year, month: end.month, day: end.day)) else {
            return 0
        }
        return calendar.dateComponents([.day], from: d1, to: d2).day ?? 0
    }
}

/// Pure in-memory shopping specification edited by the traveller.
/// Store quote CNY lives in `LioScanModeDraft.shopQuotedPriceText` as the single source of truth.
struct LioShopItemSpec: Equatable, Sendable {
    var category: LioShopCategory = .general
    var brand: String = ""
    var modelOrSKU: String = ""
    var variantOrRegion: String = ""
    var capacityOrQty: String = ""
    var accessories: String = ""
    var referencePriceText: String = "" {
        didSet {
            if referencePriceText.count > LioMenuSubtotal.maxPriceTextLength {
                referencePriceText = String(referencePriceText.prefix(LioMenuSubtotal.maxPriceTextLength))
            }
        }
    }
    var referenceSourceNote: String = "" {
        didSet {
            if referenceSourceNote.count > 120 {
                referenceSourceNote = String(referenceSourceNote.prefix(120))
            }
        }
    }
    var displayCurrency: LioCurrencyRates.Currency = .usd
    var taxIncluded: LioShopTriState = .unknown
    var internationalWarranty: LioShopTriState = .unknown
    var officialInvoiceAvailable: LioShopTriState = .unknown
    var returnPolicyNote: String = "" {
        didSet {
            if returnPolicyNote.count > 160 {
                returnPolicyNote = String(returnPolicyNote.prefix(160))
            }
        }
    }
    var estimatedArrivalDay: LioArrivalDay?
    var specMatches: [LioShopSpecKey: LioShopSpecMatch] = [:]

    var referencePriceCNY: Decimal? {
        LioMenuSubtotal.parseCNYPrice(referencePriceText)
    }

    func value(for key: LioShopSpecKey) -> String {
        switch key {
        case .brand: brand
        case .model: modelOrSKU
        case .variant: variantOrRegion
        case .capacity: capacityOrQty
        case .accessories: accessories
        }
    }

    mutating func setValue(_ raw: String, for key: LioShopSpecKey, trimWhitespace: Bool = true) {
        let clamped = LioShopKeywords.sanitizeField(raw, maxLength: 64, trimWhitespace: trimWhitespace)
        switch key {
        case .brand: brand = clamped
        case .model: modelOrSKU = clamped
        case .variant: variantOrRegion = clamped
        case .capacity: capacityOrQty = clamped
        case .accessories: accessories = clamped
        }
    }

    func match(for key: LioShopSpecKey) -> LioShopSpecMatch {
        specMatches[key] ?? .unknown
    }

    mutating func setMatch(_ state: LioShopSpecMatch, for key: LioShopSpecKey) {
        specMatches[key] = state
    }

    var itemDisplayLabel: String {
        let parts = [
            LioShopKeywords.sanitizeField(brand, maxLength: 32),
            LioShopKeywords.sanitizeField(modelOrSKU, maxLength: 32),
            LioShopKeywords.sanitizeField(variantOrRegion, maxLength: 24),
            LioShopKeywords.sanitizeField(capacityOrQty, maxLength: 24),
        ].filter { !$0.isEmpty }
        return parts.joined(separator: " ")
    }

    /// Reuses `LioCurrencyRates.convert` without inventing exchange rates offline.
    func convertedAmount(for amountCNY: Decimal?, using rates: LioCurrencyRates?) -> Decimal? {
        guard let amountCNY, let rates, displayCurrency != .cny else { return nil }
        return rates.convert(amountCNY, from: .cny, to: displayCurrency)
    }

    /// Reuses `LioCurrencyEntry` to derive formatted target currency text from a CNY quote.
    func formattedConvertedQuote(
        quotedPriceCNY: Decimal?,
        using rates: LioCurrencyRates?,
        locale: Locale = Locale(identifier: "en_US_POSIX")
    ) -> String? {
        guard let quotedPriceCNY, let rates, displayCurrency != .cny else { return nil }
        let entry = LioCurrencyEntry(active: .origin, text: LioCurrencyEntry.text(for: quotedPriceCNY, locale: locale))
        guard let derived = entry.derivedText(rates: rates, origin: .cny, destination: displayCurrency, locale: locale) else {
            return nil
        }
        return "\(displayCurrency.rawValue) \(derived)"
    }
}

/// Deterministic specification & quote comparison outcome.
/// Rules:
/// - Missing or unconfirmed key specs (`brand`, `model`, `variant`, `capacity`) never become `.sameSpecCandidate`.
/// - Price differences are strictly neutral and never assert fraud or overcharging.
/// - Craft/tea/jade/luxury categories surface objective checkpoints only (no authentication or appraisal).
struct LioShopCompareOutcome: Equatable, Sendable {
    enum Verdict: Equatable, Sendable {
        case sameSpecCandidate
        case similarOnly
        case insufficientInfo
    }

    enum PriceRelation: Equatable, Sendable {
        case higher
        case lower
        case equal
    }

    struct PriceComparison: Equatable, Sendable {
        let storeCNY: Decimal
        let referenceCNY: Decimal
        /// `storeCNY - referenceCNY`.
        let deltaCNY: Decimal
        let relation: PriceRelation

        func message(_ language: LioLanguage) -> String {
            let storeText = LioMenuSubtotal.formatCNY(storeCNY)
            let refText = LioMenuSubtotal.formatCNY(referenceCNY)
            switch relation {
            case .higher:
                let diff = LioMenuSubtotal.formatCNY(deltaCNY)
                return switch language {
                case .english:
                    "Store quote (\(storeText)) is \(diff) higher than your reference sample (\(refText)). Review edition, warranty, tax, and departure timing before deciding."
                case .chinese:
                    "店内报价（\(storeText)）比你录入的参考样本（\(refText)）高 \(diff)。建议先核对版本、保修、税费与离境前收货时间。"
                case .french:
                    "Le prix en magasin (\(storeText)) dépasse votre référence (\(refText)) de \(diff). Vérifiez la version, la garantie, les taxes et le délai avant le départ."
                case .japanese:
                    "店頭価格（\(storeText)）は参考サンプル（\(refText)）より \(diff) 高いです。仕様・保証・税金・出発前の到着時期を確認してください。"
                case .russian:
                    "Цена в магазине (\(storeText)) выше вашего образца (\(refText)) на \(diff). Проверьте версию, гарантию, налоги и срок до отъезда."
                case .spanish:
                    "El precio en tienda (\(storeText)) es \(diff) mayor que tu referencia (\(refText)). Revisa versión, garantía, impuestos y plazo antes de tu salida."
                case .korean:
                    "매장 가격(\(storeText))이 참고 샘플(\(refText))보다 \(diff) 높습니다. 버전, 보증, 세금, 출국 전 도착 일정을 먼저 확인하세요."
                case .german:
                    "Der Ladenpreis (\(storeText)) liegt \(diff) über deinem Referenzbeispiel (\(refText)). Prüfe vor deiner Entscheidung Variante, Garantie, Steuern und Lieferzeit vor der Abreise."
                }
            case .lower:
                let diff = LioMenuSubtotal.formatCNY(-deltaCNY)
                return switch language {
                case .english:
                    "Store quote (\(storeText)) is \(diff) lower than your reference sample (\(refText)). Double-check exact specs, accessories, tax, and invoice terms."
                case .chinese:
                    "店内报价（\(storeText)）比你录入的参考样本（\(refText)）低 \(diff)。请继续核对规格、配件、税费与发票条款。"
                case .french:
                    "Le prix en magasin (\(storeText)) est inférieur de \(diff) à votre référence (\(refText)). Vérifiez bien les caractéristiques, accessoires, taxes et conditions de facture."
                case .japanese:
                    "店頭価格（\(storeText)）は参考サンプル（\(refText)）より \(diff) 安いです。仕様・付属品・税金・領収書条件を再確認してください。"
                case .russian:
                    "Цена в магазине (\(storeText)) ниже вашего образца (\(refText)) на \(diff). Перепроверьте характеристики, аксессуары, налоги и условия выдачи счёта."
                case .spanish:
                    "El precio en tienda (\(storeText)) es \(diff) menor que tu referencia (\(refText)). Revisa bien especificaciones, accesorios, impuestos y factura."
                case .korean:
                    "매장 가격(\(storeText))이 참고 샘플(\(refText))보다 \(diff) 낮습니다. 사양, 구성품, 세금, 영수증 조건을 다시 확인하세요."
                case .german:
                    "Der Ladenpreis (\(storeText)) liegt \(diff) unter deinem Referenzbeispiel (\(refText)). Prüfe genaue Daten, Zubehör, Steuern und Rechnungsbedingungen doppelt."
                }
            case .equal:
                return switch language {
                case .english:
                    "Store quote matches your reference sample (\(storeText)). Check warranty, tax, and return terms."
                case .chinese:
                    "店内报价与你录入的参考样本一致（\(storeText)）。请确认保修、税费与退换规则。"
                case .french:
                    "Le prix en magasin correspond à votre référence (\(storeText)). Vérifiez la garantie, les taxes et les conditions de retour."
                case .japanese:
                    "店頭価格は参考サンプル（\(storeText)）と同じです。保証・税金・返品条件を確認してください。"
                case .russian:
                    "Цена в магазине совпадает с вашим образцом (\(storeText)). Проверьте гарантию, налоги и условия возврата."
                case .spanish:
                    "El precio en tienda coincide con tu referencia (\(storeText)). Revisa garantía, impuestos y condiciones de devolución."
                case .korean:
                    "매장 가격이 참고 샘플(\(storeText))과 같습니다. 보증, 세금, 반품 규정을 확인하세요."
                case .german:
                    "Der Ladenpreis entspricht deinem Referenzbeispiel (\(storeText)). Prüfe Garantie, Steuern und Rückgaberegeln."
                }
            }
        }
    }

    let category: LioShopCategory
    let verdict: Verdict
    let missingOrUnconfirmedSpecs: [LioShopSpecKey]
    let mismatchedSpecs: [LioShopSpecKey]
    let priceComparison: PriceComparison?
    let departureCheck: LioShopDepartureCheck

    static func evaluate(
        _ spec: LioShopItemSpec,
        quotedPriceCNY: Decimal?,
        departureDay: LioArrivalDay?,
        today: LioArrivalDay = LioArrivalDay(date: .now)
    ) -> LioShopCompareOutcome {
        var missingOrUnconfirmed: [LioShopSpecKey] = []
        var mismatched: [LioShopSpecKey] = []

        for key in LioShopSpecKey.requiredForSameSpec {
            let text = LioShopKeywords.sanitizeField(spec.value(for: key), maxLength: 64)
            let match = spec.match(for: key)
            if match == .mismatched {
                mismatched.append(key)
            } else if text.isEmpty || match == .unknown {
                missingOrUnconfirmed.append(key)
            }
        }

        if spec.match(for: .accessories) == .mismatched {
            mismatched.append(.accessories)
        }

        let verdict: Verdict
        if !mismatched.isEmpty {
            verdict = .similarOnly
        } else if !missingOrUnconfirmed.isEmpty {
            verdict = .insufficientInfo
        } else {
            verdict = .sameSpecCandidate
        }

        let priceComparison: PriceComparison?
        if let storeCNY = quotedPriceCNY, let refCNY = spec.referencePriceCNY {
            let delta = storeCNY - refCNY
            let relation: PriceRelation = delta > 0 ? .higher : (delta < 0 ? .lower : .equal)
            priceComparison = PriceComparison(storeCNY: storeCNY, referenceCNY: refCNY, deltaCNY: delta, relation: relation)
        } else {
            priceComparison = nil
        }

        let departureCheck = LioShopDepartureCheck.evaluate(
            departureDay: departureDay,
            estimatedArrivalDay: spec.estimatedArrivalDay,
            today: today
        )

        return LioShopCompareOutcome(
            category: spec.category,
            verdict: verdict,
            missingOrUnconfirmedSpecs: missingOrUnconfirmed,
            mismatchedSpecs: mismatched,
            priceComparison: priceComparison,
            departureCheck: departureCheck
        )
    }

    func verdictTitle(_ language: LioLanguage) -> String {
        switch verdict {
        case .sameSpecCandidate:
            switch language {
            case .english: "Same specs (check details)"
            case .chinese: "同规格参考项（请再核对条款）"
            case .french: "Mêmes caractéristiques (à vérifier)"
            case .japanese: "同仕様の参考項目（条件を再確認）"
            case .russian: "Совпадающие характеристики (проверьте условия)"
            case .spanish: "Mismas especificaciones (revisa detalles)"
            case .korean: "동일 사양 참고(세부 조건 확인)"
            case .german: "Gleiche Daten (Details prüfen)"
            }
        case .similarOnly:
            switch language {
            case .english: "Similar item only — specs differ"
            case .chinese: "仅作相似款参考（规格有差异）"
            case .french: "Article similaire uniquement — différences détectées"
            case .japanese: "類似品の参考のみ（仕様に違いあり）"
            case .russian: "Только похожий товар — характеристики отличаются"
            case .spanish: "Solo artículo similar: las especificaciones difieren"
            case .korean: "유사 상품 참고만 가능(사양 차이 있음)"
            case .german: "Nur ähnlicher Artikel – Daten weichen ab"
            }
        case .insufficientInfo:
            switch language {
            case .english: "More details needed — not marked same item"
            case .chinese: "信息不足，不标为同款"
            case .french: "Informations insuffisantes — non marqué comme identique"
            case .japanese: "情報不足のため同一商品とは表示しません"
            case .russian: "Недостаточно данных — не отмечено как тот же товар"
            case .spanish: "Faltan detalles: no se marca como el mismo artículo"
            case .korean: "정보 부족으로 동일 상품으로 표시하지 않음"
            case .german: "Weitere Angaben nötig – nicht als derselbe Artikel markiert"
            }
        }
    }

    func verdictSummary(_ language: LioLanguage) -> String {
        switch verdict {
        case .sameSpecCandidate:
            return switch language {
            case .english:
                "All four key specs are filled and marked matching against your reference screenshot. Still confirm tax, warranty, invoice, and return rules in store."
            case .chinese:
                "品牌、型号、版本、容量四项关键规格已填写且与参考截图一致；仍请在现场确认税费、保修、发票与退换规则。"
            case .french:
                "Les quatre caractéristiques clés sont renseignées et marquées identiques à votre capture de référence. Confirmez tout de même taxes, garantie, facture et retours en magasin."
            case .japanese:
                "ブランド・型番・地域版・容量の4項目が入力され、参考スクリーンショットと一致しています。店頭で税金・保証・領収書・返品条件も確認してください。"
            case .russian:
                "Все четыре ключевые характеристики заполнены и отмечены как совпадающие с образцом. Всё же уточните в магазине налоги, гарантию, счёт и условия возврата."
            case .spanish:
                "Las cuatro especificaciones clave están completas y marcadas como coincidentes con tu captura de referencia. Aun así confirma impuestos, garantía, factura y devoluciones en tienda."
            case .korean:
                "브랜드·모델·버전·용량 4가지 핵심 사양이 입력되고 참고 스크린샷과 일치합니다. 매장에서 세금·보증·영수증·반품 조건도 꼭 확인하세요."
            case .german:
                "Alle vier Kerndaten sind ausgefüllt und stimmen laut Prüfung mit deinem Referenz-Screenshot überein. Bestätige im Geschäft trotzdem Steuern, Garantie, Rechnung und Rückgaberegeln."
            }
        case .similarOnly:
            let titles = mismatchedSpecs.map { $0.title(language) }
            let names = (language == .english || language == .chinese)
                ? titles.joined(separator: language == .chinese ? "、" : ", ")
                : LioLocalizedFormat.list(titles, kind: .and, width: .standard, language: language)
            return switch language {
            case .english:
                "Differences found in: \(names). Compare specs and accessories separately instead of treating these as the same item."
            case .chinese:
                "以下项目存在差异：\(names)。请勿按同款比较价格。"
            case .french:
                "Différences trouvées : \(names). Comparez séparément caractéristiques et accessoires plutôt que de considérer ces articles comme identiques."
            case .japanese:
                "次の項目に違いがあります：\(names)。同一商品として比べず、仕様と付属品を個別に確認してください。"
            case .russian:
                "Есть различия в полях: \(names). Сравнивайте характеристики и аксессуары отдельно, а не как один и тот же товар."
            case .spanish:
                "Hay diferencias en: \(names). Compara especificaciones y accesorios por separado en lugar de tratarlos como el mismo artículo."
            case .korean:
                "다음 항목에 차이가 있습니다: \(names). 동일 상품으로 가격을 비교하지 말고 사양과 구성품을 따로 확인하세요."
            case .german:
                "Unterschiede bei: \(names). Vergleiche Daten und Zubehör getrennt, statt beide als denselben Artikel zu werten."
            }
        case .insufficientInfo:
            let titles = missingOrUnconfirmedSpecs.map { $0.title(language) }
            let names = (language == .english || language == .chinese)
                ? titles.joined(separator: language == .chinese ? "、" : ", ")
                : LioLocalizedFormat.list(titles, kind: .and, width: .standard, language: language)
            return switch language {
            case .english:
                "Still missing or not confirmed: \(names). Items with incomplete specs are never marked as the same model."
            case .chinese:
                "以下关键规格仍为空或未确认：\(names)。关键规格不全时不会标记为同款。"
            case .french:
                "Manquant ou non confirmé : \(names). Un article aux caractéristiques incomplètes n’est jamais marqué comme le même modèle."
            case .japanese:
                "未入力または未確認の項目：\(names)。主要仕様がそろっていない場合は同一モデルとして表示しません。"
            case .russian:
                "Не заполнено или не подтверждено: \(names). Товары с неполными характеристиками не отмечаются как одна модель."
            case .spanish:
                "Falta o no está confirmado: \(names). Los artículos con datos incompletos nunca se marcan como el mismo modelo."
            case .korean:
                "비어 있거나 미확인인 항목: \(names). 핵심 사양이 부족하면 동일 모델로 표시하지 않습니다."
            case .german:
                "Noch offen oder unbestätigt: \(names). Artikel mit unvollständigen Daten werden nie als dasselbe Modell markiert."
            }
        }
    }

    func authenticityCheckpoints(_ language: LioLanguage) -> [String] {
        category.objectiveCheckpoints(language)
    }

    func reviewReminders(_ language: LioLanguage) -> [String] {
        var reminders: [String] = []
        if let priceComparison {
            reminders.append(priceComparison.message(language))
        }
        reminders.append(departureCheck.message(language))
        reminders.append(contentsOf: authenticityCheckpoints(language))
        return reminders
    }
}

/// Gate helper for jumping from the Shop staff inquiry card to Face to Face.
/// Only returns `true` (allowing the caller to dismiss the inquiry sheet) when the feature gate allows opening
/// AND the router accepts the route.
enum LioShopFaceToFaceAction {
    static func perform(
        canOpen: () -> Bool,
        openRoute: () -> Bool
    ) -> Bool {
        guard canOpen() else { return false }
        return openRoute()
    }
}

/// Builds a large-Chinese store-staff inquiry card for `LioShowCardSheet`.
/// Dual-track invariant: `leadZH`, `mainZH`, `detailsZH`, and `noteZH` are always pure Chinese (`zh`);
/// only the traveller-side explanation fields (`english`, `noteEN`) follow `language`.
enum LioShopInquiryCard {
    static func content(
        spec: LioShopItemSpec,
        quotedPriceCNY: Decimal?,
        barcodes: [String] = [],
        language: LioLanguage = .english
    ) -> LioShowCardContent {
        var leadParts: [String] = []
        let label = spec.itemDisplayLabel
        if !label.isEmpty {
            leadParts.append(label)
        } else if let code = barcodes.first.map({ LioShopKeywords.sanitizeField($0, maxLength: 32) }), !code.isEmpty {
            leadParts.append("条码 \(code)")
        }
        if let quotedPriceCNY {
            leadParts.append("报价 \(LioMenuSubtotal.formatCNY(quotedPriceCNY))")
        }

        let questionsZH = [
            "1. 是否有官方小票或正规发票？",
            "2. 这个价格是否含税？能否办理退税？",
            "3. 是否支持国际保修或官方保修？",
            "4. 退换货期限和条件是什么？",
        ]
        let travellerLines: [String] = switch language {
        case .english, .chinese:
            [
                "1. Is an official sales slip or formal invoice included?",
                "2. Does this price include tax, and is tax refund available?",
                "3. Does it include international or official warranty?",
                "4. What are the return and exchange rules and time limits?",
            ]
        case .french:
            [
                "1. Un ticket officiel ou une facture réglementaire est-il fourni ?",
                "2. Ce prix inclut-il les taxes et la détaxe est-elle possible ?",
                "3. Une garantie internationale ou officielle est-elle incluse ?",
                "4. Quelles sont les conditions et délais de retour ou d’échange ?",
            ]
        case .japanese:
            [
                "1. 公式レシートまたは正規の領収書は発行されますか？",
                "2. この価格は税込ですか？免税手続きはできますか？",
                "3. 国際保証または公式保証は付きますか？",
                "4. 返品・交換の期限と条件を教えてください。",
            ]
        case .russian:
            [
                "1. Выдаётся ли официальный чек или счёт-фактура?",
                "2. Включены ли налоги в эту цену и возможен ли возврат налога?",
                "3. Есть ли международная или официальная гарантия?",
                "4. Каковы сроки и условия возврата или обмена?",
            ]
        case .spanish:
            [
                "1. ¿Incluye comprobante oficial o factura formal?",
                "2. ¿Este precio incluye impuestos y se puede tramitar la devolución?",
                "3. ¿Incluye garantía internacional u oficial?",
                "4. ¿Cuáles son las condiciones y plazos de cambio o devolución?",
            ]
        case .korean:
            [
                "1. 공식 영수증이나 정식 세금계산서가 제공되나요?",
                "2. 이 가격에 세금이 포함되나요? 택스 리펀드가 가능한가요?",
                "3. 국제 보증 또는 공식 보증이 지원되나요?",
                "4. 교환·환불 기한과 조건은 어떻게 되나요?",
            ]
        case .german:
            [
                "1. Gibt es einen offiziellen Kaufbeleg oder eine reguläre Rechnung?",
                "2. Enthält dieser Preis die Steuern und ist eine Steuerrückerstattung möglich?",
                "3. Gilt eine internationale oder offizielle Garantie?",
                "4. Wie lauten Fristen und Bedingungen für Rückgabe oder Umtausch?",
            ]
        }
        let travellerNote: String = switch language {
        case .english, .chinese:
            "For in-store questions only — no authenticity or appraisal claims."
        case .french:
            "Pour les questions en magasin uniquement — aucune déclaration d’authenticité ni d’évaluation."
        case .japanese:
            "店頭での確認用のみです。真贋判定や価格査定は含まれません。"
        case .russian:
            "Только для вопросов в магазине — без заявлений о подлинности или оценке."
        case .spanish:
            "Solo para preguntas en la tienda: sin afirmaciones de autenticidad ni tasación."
        case .korean:
            "매장 문의용이며 진위 판별이나 가치 산정 내용은 포함되지 않습니다."
        case .german:
            "Nur für Fragen im Geschäft – keine Aussagen zu Echtheit oder Wert."
        }

        return LioShowCardContent(
            leadZH: leadParts.isEmpty ? "您好，我想确认这件商品：" : "您好，我想确认：\(leadParts.joined(separator: " · "))",
            mainZH: "请问以下四项怎么算？",
            detailsZH: questionsZH,
            english: travellerLines,
            noteZH: "仅供现场沟通确认，不含真伪判断或估价信息。",
            noteEN: travellerNote,
            presentation: .general
        )
    }
}

/// Single OCR line extracted on device. Always starts unconfirmed until the traveller taps to apply or edit.
struct LioShopOCRLine: Identifiable, Equatable, Sendable {
    let id: Int
    let text: String
    let suggestedField: LioShopSpecKey?
    var isConfirmed: Bool

    init(id: Int, text: String, suggestedField: LioShopSpecKey? = nil, isConfirmed: Bool = false) {
        self.id = id
        self.text = text
        self.suggestedField = suggestedField
        self.isConfirmed = isConfirmed
    }
}

/// Session-only gift request (never saved to Lio memory or dietary/allergy profiles).
struct LioShopGiftRequest: Equatable, Sendable {
    enum RecipientRelation: String, CaseIterable, Identifiable, Sendable {
        case parents
        case partner
        case friend
        case colleague
        case child
        case host

        var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .parents:
                switch language {
                case .english: "Parents"
                case .chinese: "父母"
                case .french: "Parents"
                case .japanese: "両親"
                case .russian: "Родители"
                case .spanish: "Padres"
                case .korean: "부모님"
                case .german: "Eltern"
                }
            case .partner:
                switch language {
                case .english: "Partner"
                case .chinese: "伴侣"
                case .french: "Partenaire"
                case .japanese: "パートナー"
                case .russian: "Партнёр"
                case .spanish: "Pareja"
                case .korean: "연인·배우자"
                case .german: "Partner:in"
                }
            case .friend:
                switch language {
                case .english: "Friend"
                case .chinese: "朋友"
                case .french: "Ami(e)"
                case .japanese: "友人"
                case .russian: "Друг"
                case .spanish: "Amistad"
                case .korean: "친구"
                case .german: "Freund:in"
                }
            case .colleague:
                switch language {
                case .english: "Colleague"
                case .chinese: "同事"
                case .french: "Collègue"
                case .japanese: "同僚"
                case .russian: "Коллега"
                case .spanish: "Colega"
                case .korean: "동료"
                case .german: "Kolleg:in"
                }
            case .child:
                switch language {
                case .english: "Child"
                case .chinese: "孩子"
                case .french: "Enfant"
                case .japanese: "子ども"
                case .russian: "Ребёнок"
                case .spanish: "Niño/a"
                case .korean: "아이"
                case .german: "Kind"
                }
            case .host:
                switch language {
                case .english: "Host"
                case .chinese: "东道主 / 长辈"
                case .french: "Hôte"
                case .japanese: "ホスト・目上の方"
                case .russian: "Хозяин / старший"
                case .spanish: "Anfitrión"
                case .korean: "호스트·어른"
                case .german: "Gastgeber:in"
                }
            }
        }
    }

    enum BudgetBand: String, CaseIterable, Identifiable, Sendable {
        case under100
        case from100To300
        case from300To800
        case over800

        var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .under100:
                switch language {
                case .english: "Under ¥100"
                case .chinese: "¥100 以内"
                case .french: "Moins de ¥100"
                case .japanese: "¥100 未満"
                case .russian: "До ¥100"
                case .spanish: "Menos de ¥100"
                case .korean: "¥100 미만"
                case .german: "Unter ¥100"
                }
            case .from100To300: "¥100–¥300"
            case .from300To800: "¥300–¥800"
            case .over800:
                switch language {
                case .english: "Over ¥800"
                case .chinese: "¥800 以上"
                case .french: "Plus de ¥800"
                case .japanese: "¥800 以上"
                case .russian: "От ¥800"
                case .spanish: "Más de ¥800"
                case .korean: "¥800 이상"
                case .german: "Über ¥800"
                }
            }
        }
    }

    enum LuggageConstraint: String, CaseIterable, Identifiable, Sendable {
        case carryOnOnly
        case checkedBagAllowed
        case fragileSensitive
        case noLiquids
        case lightweightOnly

        var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .carryOnOnly:
                switch language {
                case .english: "Carry-on only"
                case .chinese: "仅手提登机"
                case .french: "Bagage cabine"
                case .japanese: "機内持ち込みのみ"
                case .russian: "Только ручная кладь"
                case .spanish: "Solo equipaje de mano"
                case .korean: "기내 반입만"
                case .german: "Nur Handgepäck"
                }
            case .checkedBagAllowed:
                switch language {
                case .english: "Checked bag OK"
                case .chinese: "可托运"
                case .french: "Soute possible"
                case .japanese: "預け入れ可"
                case .russian: "Можно в багаж"
                case .spanish: "Apto para facturar"
                case .korean: "위탁 수하물 가능"
                case .german: "Aufgabegepäck OK"
                }
            case .fragileSensitive:
                switch language {
                case .english: "Avoid fragile items"
                case .chinese: "避开易碎"
                case .french: "Éviter le fragile"
                case .japanese: "割れ物を避ける"
                case .russian: "Без хрупкого"
                case .spanish: "Evitar frágiles"
                case .korean: "파손 주의 제외"
                case .german: "Nichts Zerbrechliches"
                }
            case .noLiquids:
                switch language {
                case .english: "No liquids"
                case .chinese: "不含液体"
                case .french: "Sans liquides"
                case .japanese: "液体なし"
                case .russian: "Без жидкостей"
                case .spanish: "Sin líquidos"
                case .korean: "액체 제외"
                case .german: "Keine Flüssigkeiten"
                }
            case .lightweightOnly:
                switch language {
                case .english: "Lightweight"
                case .chinese: "轻便优先"
                case .french: "Léger"
                case .japanese: "軽量優先"
                case .russian: "Лёгкий вес"
                case .spanish: "Ligero"
                case .korean: "가벼운 선물"
                case .german: "Leichtgewicht"
                }
            }
        }
    }

    var relation: RecipientRelation = .friend
    var budget: BudgetBand = .from100To300
    var constraints: Set<LuggageConstraint> = [.carryOnOnly]

    var avoidsLiquids: Bool {
        constraints.contains(.carryOnOnly) || constraints.contains(.noLiquids)
    }

    var avoidsFragile: Bool {
        constraints.contains(.fragileSensitive)
    }

    var prefersLightweight: Bool {
        constraints.contains(.lightweightOnly) || constraints.contains(.carryOnOnly)
    }
}

struct LioShopGiftLocalizedText: Equatable, Sendable {
    let title: String
    let why: String
    let tradeoff: String
    let packingNote: String
}

struct LioShopGiftSuggestion: Equatable, Sendable {
    let titleEN: String
    let titleZH: String
    let whyEN: String
    let whyZH: String
    let tradeoffEN: String
    let tradeoffZH: String
    let packingNoteEN: String
    let packingNoteZH: String
    let budgetHintEN: String
    let budgetHintZH: String
    let containsLiquid: Bool
    let isFragile: Bool
    var budgetBand: LioShopGiftRequest.BudgetBand? = nil
    var localizations: [LioLanguage: LioShopGiftLocalizedText] = [:]

    func title(_ language: LioLanguage) -> String {
        switch language {
        case .chinese: titleZH
        case .english: titleEN
        default: localizations[language]?.title ?? titleEN
        }
    }

    func why(_ language: LioLanguage) -> String {
        switch language {
        case .chinese: whyZH
        case .english: whyEN
        default: localizations[language]?.why ?? whyEN
        }
    }

    func tradeoff(_ language: LioLanguage) -> String {
        switch language {
        case .chinese: tradeoffZH
        case .english: tradeoffEN
        default: localizations[language]?.tradeoff ?? tradeoffEN
        }
    }

    func packingNote(_ language: LioLanguage) -> String {
        switch language {
        case .chinese: packingNoteZH
        case .english: packingNoteEN
        default: localizations[language]?.packingNote ?? packingNoteEN
        }
    }

    func budgetHint(_ language: LioLanguage) -> String {
        switch language {
        case .chinese: budgetHintZH
        case .english: budgetHintEN
        default: budgetBand?.title(language) ?? budgetHintEN
        }
    }
}

struct LioShopGiftPlan: Equatable, Sendable {
    let primary: LioShopGiftSuggestion
    let alternative: LioShopGiftSuggestion

    static func privacyNotice(_ language: LioLanguage) -> String {
        switch language {
        case .english:
            "For this session only — not saved to Lio memory or dietary notes."
        case .chinese:
            "仅限当次参考，不会保存到 Lio 记忆或饮食过敏档案。"
        case .french:
            "Pour cette session uniquement — non enregistré dans la mémoire Lio ni dans vos notes alimentaires."
        case .japanese:
            "今回の画面限りで、Lio の記憶や食事・アレルギー記録には保存されません。"
        case .russian:
            "Только для этого сеанса — не сохраняется в памяти Lio и в заметках о питании."
        case .spanish:
            "Solo para esta sesión: no se guarda en la memoria de Lio ni en tus notas alimentarias."
        case .korean:
            "이번 세션에서만 참고하며 Lio 기억이나 식단·알레르기 메모에 저장되지 않습니다."
        case .german:
            "Nur für diese Sitzung – wird nicht in Lios Erinnerungen oder Ernährungsnotizen gespeichert."
        }
    }
}

/// Pure on-device rule engine returning 1 primary option + 1 distinct-tradeoff alternative.
enum LioShopGiftRecommender {
    static func suggest(for request: LioShopGiftRequest) -> LioShopGiftPlan {
        let primary = primarySuggestion(for: request)
        let alternative = alternativeSuggestion(for: request, avoidingTitle: primary.titleZH)
        return LioShopGiftPlan(primary: primary, alternative: alternative)
    }

    private static func primarySuggestion(for request: LioShopGiftRequest) -> LioShopGiftSuggestion {
        let budgetLabel = request.budget.title(.english)
        let budgetLabelZH = request.budget.title(.chinese)
        switch request.relation {
        case .parents, .host:
            if request.budget == .under100 {
                return LioShopGiftSuggestion(
                    titleEN: "Tin-boxed loose-leaf tea (dry)",
                    titleZH: "铁罐装干茶（小罐装）",
                    whyEN: "Easy to share and has clear production date and net-weight labels.",
                    whyZH: "便于长辈日常泡饮，包装通常清晰标注产地、净含量与生产日期。",
                    tradeoffEN: "Compact tin feels modest compared with larger gift sets.",
                    tradeoffZH: "小罐包装相对朴素，礼盒感弱于大套盒。",
                    packingNoteEN: "Dry solid — fits carry-on and checked bags. Check label for weight.",
                    packingNoteZH: "干态固体，手提或托运都稳妥，注意查看净含量标签。",
                    budgetHintEN: budgetLabel,
                    budgetHintZH: budgetLabelZH,
                    containsLiquid: false,
                    isFragile: false,
                    budgetBand: request.budget,
                    localizations: [
                        .french: LioShopGiftLocalizedText(
                            title: "Boîte en métal de thé en vrac (sec)",
                            why: "Facile à partager, avec date de production et poids net clairement indiqués.",
                            tradeoff: "La petite boîte reste plus sobre qu’un grand coffret.",
                            packingNote: "Produit sec — passe en cabine et en soute. Vérifiez le poids sur l’étiquette."
                        ),
                        .japanese: LioShopGiftLocalizedText(
                            title: "缶入り茶葉（乾燥・小缶）",
                            why: "日常使いしやすく、産地や内容量・製造日の表示が分かりやすいです。",
                            tradeoff: "大きなギフト箱に比べると控えめな印象です。",
                            packingNote: "乾燥した固形物のため機内・預け入れとも扱いやすいです。内容量表示をご確認ください。"
                        ),
                        .russian: LioShopGiftLocalizedText(
                            title: "Листовой сухой чай в жестяной банке",
                            why: "Удобно делиться; обычно чётко указаны дата производства и масса нетто.",
                            tradeoff: "Компактная банка выглядит скромнее большого подарочного набора.",
                            packingNote: "Сухой продукт — подходит для ручной клади и багажа. Проверьте массу на этикетке."
                        ),
                        .spanish: LioShopGiftLocalizedText(
                            title: "Té suelto en lata metálica (seco)",
                            why: "Fácil de compartir y suele mostrar claramente fecha de elaboración y peso neto.",
                            tradeoff: "La lata pequeña resulta más sencilla que un estuche grande.",
                            packingNote: "Producto seco: apto para cabina y facturación. Revisa el peso en la etiqueta."
                        ),
                        .korean: LioShopGiftLocalizedText(
                            title: "철제 캔 잎차(건조·소용량)",
                            why: "나누어 마시기 좋고 제조일과 순중량 라벨이 또렷하게 적혀 있습니다.",
                            tradeoff: "큰 선물 세트에 비해 포장이 다소 소박합니다.",
                            packingNote: "건조 고체라 기내·위탁 모두 무난합니다. 순중량 라벨을 확인하세요."
                        ),
                        .german: LioShopGiftLocalizedText(
                            title: "Loser Tee in der Metalldose (trocken)",
                            why: "Leicht zu teilen, mit klar angegebenem Herstellungsdatum und Nettogewicht.",
                            tradeoff: "Die kompakte Dose wirkt schlichter als große Geschenksets.",
                            packingNote: "Trockenes Gut – geeignet für Hand- und Aufgabegepäck. Gewicht auf dem Etikett prüfen."
                        ),
                    ]
                )
            }
            return LioShopGiftSuggestion(
                titleEN: "Silk blend scarf (care-labelled)",
                titleZH: "带成分标牌的丝巾 / 披肩",
                whyEN: "Lightweight, non-liquid, and suits formal gifting when fabric content is clearly labelled.",
                whyZH: "轻便不含液体，查看面料成分与洗护标牌后适合送给父母或长辈。",
                tradeoffEN: "Colour preferences vary — choose neutral tones and ask about exchange terms.",
                tradeoffZH: "花色偏好因人而异，建议选中性色并确认退换规则。",
                packingNoteEN: "Soft, non-fragile, easy to fold flat in a carry-on.",
                packingNoteZH: "柔软不易碎，折叠后很适合放进随身包。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: false,
                budgetBand: request.budget,
                localizations: [
                    .french: LioShopGiftLocalizedText(
                        title: "Écharpe en mélange de soie (étiquetée)",
                        why: "Légère, sans liquide, adaptée à un cadeau soigné lorsque la composition est indiquée.",
                        tradeoff: "Les goûts en couleurs varient — préférez des tons neutres et vérifiez l’échange.",
                        packingNote: "Souple, non fragile, facile à plier à plat en cabine."
                    ),
                    .japanese: LioShopGiftLocalizedText(
                        title: "シルク混スカーフ（素材表示あり）",
                        why: "軽量で液体を含まず、素材・洗濯表示を確認すれば贈答用にも向いています。",
                        tradeoff: "色柄の好みが分かれるため、落ち着いた色を選び交換条件をご確認ください。",
                        packingNote: "柔らかく割れにくいため、折りたたんで機内持ち込みバッグに入ります。"
                    ),
                    .russian: LioShopGiftLocalizedText(
                        title: "Шарф из смесового шёлка (с биркой состава)",
                        why: "Лёгкий, без жидкостей и уместен для формального подарка при чёткой маркировке ткани.",
                        tradeoff: "Предпочтения по цветам различаются — выбирайте нейтральные оттенки и уточните обмен.",
                        packingNote: "Мягкий, не хрупкий, легко складывается в ручную кладь."
                    ),
                    .spanish: LioShopGiftLocalizedText(
                        title: "Pañuelo de mezcla de seda (con etiqueta)",
                        why: "Ligero, sin líquidos y adecuado para un regalo formal si la composición está clara.",
                        tradeoff: "Los gustos de color varían: elige tonos neutros y consulta condiciones de cambio.",
                        packingNote: "Suave, no frágil y fácil de doblar plano en el equipaje de mano."
                    ),
                    .korean: LioShopGiftLocalizedText(
                        title: "실크 혼방 스카프(소재 라벨 부착)",
                        why: "가볍고 액체가 없으며 소재·세탁 라벨이 명확해 격식 있는 선물로 어울립니다.",
                        tradeoff: "색상 취향이 다를 수 있어 무난한 톤을 고르고 교환 조건을 확인하세요.",
                        packingNote: "부드럽고 깨지지 않아 기내 가방에 납작하게 접어 넣기 좋습니다."
                    ),
                    .german: LioShopGiftLocalizedText(
                        title: "Seidenmisch-Schal (mit Pflegeetikett)",
                        why: "Leicht, flüssigkeitsfrei und bei klarer Materialangabe ideal als gepflegtes Geschenk.",
                        tradeoff: "Farbvorlieben variieren – wähle neutrale Töne und frag nach Umtauschregeln.",
                        packingNote: "Weich, unzerbrechlich und flach im Handgepäck verstaubar."
                    ),
                ]
            )
        case .partner:
            return LioShopGiftSuggestion(
                titleEN: "Embroidered silk pouch or scarf",
                titleZH: "刺绣真丝小包或围巾",
                whyEN: "Compact keepsake with clear textile labels and no liquid restriction.",
                whyZH: "便携且具纪念感，查看织物成分标牌即可，无液体携带限制。",
                tradeoffEN: "More personal style risk than shareable food gifts.",
                tradeoffZH: "相比共享茶点更偏个人审美，需提前留意对方常用风格。",
                packingNoteEN: "Flat, non-fragile, fits carry-on easily.",
                packingNoteZH: "扁平不易碎，适合手提行李。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: false,
                budgetBand: request.budget,
                localizations: [
                    .french: LioShopGiftLocalizedText(
                        title: "Pochette ou foulard en soie brodée",
                        why: "Souvenir compact avec étiquette textile claire et sans restriction de liquide.",
                        tradeoff: "Dépend davantage du style personnel que des cadeaux gourmands à partager.",
                        packingNote: "Plat, non fragile, se glisse facilement en cabine."
                    ),
                    .japanese: LioShopGiftLocalizedText(
                        title: "刺繍入りシルクポーチ／スカーフ",
                        why: "コンパクトで記念になり、素材表示を確認すれば液体制限もありません。",
                        tradeoff: "分け合えるお茶やお菓子に比べると好みの差が出やすいです。",
                        packingNote: "薄くて割れにくく、機内持ち込みにも便利です。"
                    ),
                    .russian: LioShopGiftLocalizedText(
                        title: "Вышитый шёлковый мешочек или платок",
                        why: "Компактный сувенир с понятной биркой ткани и без ограничений по жидкостям.",
                        tradeoff: "Сильнее зависит от личного вкуса, чем угощения для компании.",
                        packingNote: "Плоский, не хрупкий, легко помещается в ручную кладь."
                    ),
                    .spanish: LioShopGiftLocalizedText(
                        title: "Bolsa o pañuelo de seda bordada",
                        why: "Recuerdo compacto con etiqueta textil clara y sin restricciones de líquidos.",
                        tradeoff: "Depende más del estilo personal que los regalos gastronómicos compartibles.",
                        packingNote: "Plano, no frágil y fácil de llevar en equipaje de mano."
                    ),
                    .korean: LioShopGiftLocalizedText(
                        title: "자수 실크 파우치 또는 스카프",
                        why: "휴대하기 좋고 기념성이 있으며 섬유 라벨만 확인하면 액체 제한이 없습니다.",
                        tradeoff: "나눠 먹는 다과보다 개인 취향을 더 타는 편입니다.",
                        packingNote: "납작하고 깨지지 않아 기내 수하물에 잘 들어갑니다."
                    ),
                    .german: LioShopGiftLocalizedText(
                        title: "Besticktes Seidenetui oder Seidentuch",
                        why: "Kompaktes Andenken mit klarem Textiletikett und ohne Flüssigkeitsbeschränkung.",
                        tradeoff: "Stärker vom persönlichen Geschmack abhängig als gemeinsamer Genuss.",
                        packingNote: "Flach, unzerbrechlich, passt mühelos ins Handgepäck."
                    ),
                ]
            )
        case .colleague:
            return LioShopGiftSuggestion(
                titleEN: "Individually wrapped tea bags or dry biscuits",
                titleZH: "独立小包茶叶或干式茶点",
                whyEN: "Easy to divide at the office; pick packs with full ingredient and date labels.",
                whyZH: "方便在办公室分享，挑选配料表与保质期标注清晰的产品。",
                tradeoffEN: "Takes more bag volume than small stationery sets.",
                tradeoffZH: "相比文创书签占包体积更大。",
                packingNoteEN: "Dry solid — avoid crushing thin biscuit boxes in soft bags.",
                packingNoteZH: "干态固体，软包携带时注意盒身防压。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: false,
                budgetBand: request.budget,
                localizations: [
                    .french: LioShopGiftLocalizedText(
                        title: "Sachets de thé ou biscuits secs emballés individuellement",
                        why: "Faciles à partager au bureau ; choisissez des paquets aux ingrédients et dates clairs.",
                        tradeoff: "Prend plus de place qu’un petit lot de papeterie.",
                        packingNote: "Produit sec — évitez d’écraser les boîtes fines dans un sac souple."
                    ),
                    .japanese: LioShopGiftLocalizedText(
                        title: "個包装のお茶・焼き菓子",
                        why: "職場で配りやすく、成分表示や賞味期限がはっきりした商品を選べます。",
                        tradeoff: "小さな文具セットよりバッグの中でかさばります。",
                        packingNote: "乾燥品ですが、柔らかいバッグでは箱がつぶれないようご注意ください。"
                    ),
                    .russian: LioShopGiftLocalizedText(
                        title: "Порционный чай или сухое печенье в упаковке",
                        why: "Удобно раздать в офисе; выбирайте пачки с полным составом и сроком годности.",
                        tradeoff: "Занимает больше места в сумке, чем набор канцелярии.",
                        packingNote: "Сухой продукт — берегите тонкие коробки в мягкой сумке."
                    ),
                    .spanish: LioShopGiftLocalizedText(
                        title: "Bolsitas de té o galletas secas individuales",
                        why: "Fáciles de repartir en la oficina; elige envases con ingredientes y fecha claros.",
                        tradeoff: "Ocupa más espacio que un pequeño juego de papelería.",
                        packingNote: "Producto seco: evita aplastar cajas finas en bolsos blandos."
                    ),
                    .korean: LioShopGiftLocalizedText(
                        title: "개별 포장 티백 또는 건식 다과",
                        why: "사무실에서 나누기 쉽고 성분표와 유통기한 표시가 명확한 제품을 고를 수 있습니다.",
                        tradeoff: "작은 문구 세트보다 가방 부피를 더 차지합니다.",
                        packingNote: "건조 식품이며 천 가방에 넣을 때는 얇은 상자가 눌리지 않게 주의하세요."
                    ),
                    .german: LioShopGiftLocalizedText(
                        title: "Einzeln verpackte Teebeutel oder trockenes Gebäck",
                        why: "Im Büro leicht zu teilen; wähle Packungen mit klaren Zutaten- und Datumsangaben.",
                        tradeoff: "Nimmt mehr Platz ein als ein kleines Schreibwarenset.",
                        packingNote: "Trockenes Gut – dünne Gebäckschachteln in weichen Taschen vor Druck schützen."
                    ),
                ]
            )
        case .child:
            return LioShopGiftSuggestion(
                titleEN: "Illustrated museum stationery & sticker set",
                titleZH: "博物馆插画文具 / 贴纸套装",
                whyEN: "Playful, lightweight, non-liquid, and age-label friendly.",
                whyZH: "趣味性强、轻便不含液体，购买前查看适用年龄标签即可。",
                tradeoffEN: "Less durable than plush toys for very young children.",
                tradeoffZH: "对低龄儿童而言不如毛绒玩具耐玩。",
                packingNoteEN: "Flat and non-fragile for carry-on or backpack.",
                packingNoteZH: "平整不易碎，可随身携带。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: false,
                budgetBand: request.budget,
                localizations: [
                    .french: LioShopGiftLocalizedText(
                        title: "Coffret papeterie et autocollants illustrés de musée",
                        why: "Ludique, léger, sans liquide et facile à vérifier selon l’âge indiqué.",
                        tradeoff: "Moins durable qu’une peluche pour les très jeunes enfants.",
                        packingNote: "Plat et non fragile pour le sac à dos ou la cabine."
                    ),
                    .japanese: LioShopGiftLocalizedText(
                        title: "ミュージアムのイラスト文具・シールセット",
                        why: "楽しくて軽く、液体なし。対象年齢ラベルも確認しやすいです。",
                        tradeoff: "小さなお子さんにはぬいぐるみほど丈夫ではありません。",
                        packingNote: "平らで割れにくく、リュックや機内持ち込みに向きます。"
                    ),
                    .russian: LioShopGiftLocalizedText(
                        title: "Набор музейной канцелярии и наклеек",
                        why: "Яркий, лёгкий, без жидкостей; удобно проверить возрастную маркировку.",
                        tradeoff: "Менее долговечен, чем мягкая игрушка для малышей.",
                        packingNote: "Плоский и не хрупкий — подойдёт для рюкзака и ручной клади."
                    ),
                    .spanish: LioShopGiftLocalizedText(
                        title: "Set de papelería y pegatinas ilustradas de museo",
                        why: "Divertido, ligero, sin líquidos y fácil de revisar por edad recomendada.",
                        tradeoff: "Menos duradero que un peluche para niños muy pequeños.",
                        packingNote: "Plano y no frágil para mochila o equipaje de mano."
                    ),
                    .korean: LioShopGiftLocalizedText(
                        title: "박물관 일러스트 문구·스티커 세트",
                        why: "아기자기하고 가벼우며 액체가 없고 권장 연령 라벨도 확인하기 쉽습니다.",
                        tradeoff: "아주 어린 아이에게는 인형보다 내구성이 떨어집니다.",
                        packingNote: "납작하고 깨지지 않아 배낭이나 기내 가방에 넣기 좋습니다."
                    ),
                    .german: LioShopGiftLocalizedText(
                        title: "Illustriertes Museums-Schreibwaren- & Stickerset",
                        why: "Verspielt, leicht, flüssigkeitsfrei und gut anhand der Altersangabe prüfbar.",
                        tradeoff: "Für sehr kleine Kinder weniger robust als ein Plüschtier.",
                        packingNote: "Flach und unzerbrechlich für Rucksack oder Handgepäck."
                    ),
                ]
            )
        case .friend:
            return LioShopGiftSuggestion(
                titleEN: "Enamel pin or metal bookmark set",
                titleZH: "金属书签或珐琅徽章礼盒",
                whyEN: "Light, durable, and easy to pick by city theme.",
                whyZH: "轻便耐用，可按城市主题挑选，不容易撞款。",
                tradeoffEN: "Display keepsake rather than an everyday consumable.",
                tradeoffZH: "更偏纪念收藏，实用消耗属性不如茶点。",
                packingNoteEN: "Solid, non-liquid, non-fragile; compact in carry-on.",
                packingNoteZH: "固体无液体且不易碎，非常省空间。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: false,
                budgetBand: request.budget,
                localizations: [
                    .french: LioShopGiftLocalizedText(
                        title: "Pin’s en émail ou marque-page en métal",
                        why: "Léger, solide et facile à choisir selon le thème de la ville.",
                        tradeoff: "Plus décoratif qu’un cadeau consommable au quotidien.",
                        packingNote: "Solide, sans liquide et non fragile ; très compact en cabine."
                    ),
                    .japanese: LioShopGiftLocalizedText(
                        title: "エナメルピン／金属製しおりセット",
                        why: "軽くて丈夫で、都市ごとのテーマから選びやすいです。",
                        tradeoff: "お茶やお菓子のような消耗品より記念品寄りです。",
                        packingNote: "固形で液体なし・割れにくく、機内持ち込みでも場所を取りません。"
                    ),
                    .russian: LioShopGiftLocalizedText(
                        title: "Эмалевый значок или металлическая закладка",
                        why: "Лёгкий, прочный сувенир, легко подобрать по теме города.",
                        tradeoff: "Скорее памятная вещь, чем расходный подарок на каждый день.",
                        packingNote: "Твёрдый, без жидкостей и не хрупкий — очень компактно."
                    ),
                    .spanish: LioShopGiftLocalizedText(
                        title: "Pin esmaltado o marcapáginas metálico",
                        why: "Ligero, duradero y fácil de elegir según la ciudad.",
                        tradeoff: "Más un recuerdo decorativo que un producto de consumo diario.",
                        packingNote: "Sólido, sin líquidos y no frágil: muy compacto en cabina."
                    ),
                    .korean: LioShopGiftLocalizedText(
                        title: "에나멜 배지 또는 금속 책갈피 세트",
                        why: "가볍고 튼튼하며 도시 테마에 맞춰 고르기 쉽습니다.",
                        tradeoff: "일상적으로 소모하는 다과보다 기념·소장 성격이 강합니다.",
                        packingNote: "고체·무액체·비파손 품목이라 기내에서 자리를 거의 차지하지 않습니다."
                    ),
                    .german: LioShopGiftLocalizedText(
                        title: "Emaille-Pin oder Metall-Lesezeichen-Set",
                        why: "Leicht, langlebig und passend zum Stadtmotiv wählbar.",
                        tradeoff: "Eher ein Andenken zum Aufbewahren als etwas zum Verbrauchen.",
                        packingNote: "Fest, flüssigkeitsfrei, unzerbrechlich – sehr kompakt im Handgepäck."
                    ),
                ]
            )
        }
    }

    private static func alternativeSuggestion(
        for request: LioShopGiftRequest,
        avoidingTitle: String
    ) -> LioShopGiftSuggestion {
        let budgetLabel = request.budget.title(.english)
        let budgetLabelZH = request.budget.title(.chinese)

        if !request.avoidsFragile && !request.prefersLightweight && request.budget != .under100 {
            let ceramic = LioShopGiftSuggestion(
                titleEN: "Hand-painted ceramic teacup (boxed)",
                titleZH: "彩绘陶瓷茶杯（礼盒装）",
                whyEN: "Strong visual craft presence when you have checked luggage room and padded packaging.",
                whyZH: "在可托运且有防震包装的情况下，仪式感与陈列感更强。",
                tradeoffEN: "Heavier and fragile — requires padded wrapping in checked baggage.",
                tradeoffZH: "较重且易碎，需要仔细防震包裹后再携带或托运。",
                packingNoteEN: "Fragile item: request foam box and keep away from hard bag edges.",
                packingNoteZH: "易碎品：建议要求泡沫盒包装，避免贴近箱壁。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: true,
                budgetBand: request.budget,
                localizations: [
                    .french: LioShopGiftLocalizedText(
                        title: "Tasse à thé en céramique peinte (coffret)",
                        why: "Belle présence artisanale si vous avez de la place en soute et un emballage rembourré.",
                        tradeoff: "Plus lourde et fragile — nécessite une protection soignée en soute.",
                        packingNote: "Article fragile : demandez une boîte en mousse et éloignez des bords durs."
                    ),
                    .japanese: LioShopGiftLocalizedText(
                        title: "手描き陶磁器の湯呑み（箱入り）",
                        why: "預け入れ荷物に余裕と緩衝材があれば、工芸品らしい存在感があります。",
                        tradeoff: "重くて割れやすいため、丁寧な緩衝梱包が必要です。",
                        packingNote: "割れ物：発泡スチロール箱を依頼し、スーツケースの角から離して入れてください。"
                    ),
                    .russian: LioShopGiftLocalizedText(
                        title: "Расписная керамическая чашка (в коробке)",
                        why: "Выразительный ремесленный подарок при наличии места в багаже и защитной упаковки.",
                        tradeoff: "Тяжелее и хрупче — нужна плотная защитная упаковка в багаже.",
                        packingNote: "Хрупкий товар: попросите пенопластовую коробку и кладите подальше от краёв."
                    ),
                    .spanish: LioShopGiftLocalizedText(
                        title: "Taza de cerámica pintada a mano (estuche)",
                        why: "Gran presencia artesanal si tienes espacio facturado y embalaje acolchado.",
                        tradeoff: "Más pesada y frágil: requiere protección en equipaje facturado.",
                        packingNote: "Artículo frágil: pide caja protectora de espuma y aléjalo de los bordes duros."
                    ),
                    .korean: LioShopGiftLocalizedText(
                        title: "핸드페인팅 도자기 찻잔(선물 상자)",
                        why: "위탁 수하물 여유와 완충 포장이 있다면 공예품다운 존재감이 큽니다.",
                        tradeoff: "무겁고 깨지기 쉬워 꼼꼼한 완충 포장이 필요합니다.",
                        packingNote: "파손 주의 품목: 완충 박스 포장을 요청하고 캐리어 모서리에서 떨어뜨려 넣으세요."
                    ),
                    .german: LioShopGiftLocalizedText(
                        title: "Handbemalte Keramik-Teetasse (Geschenkbox)",
                        why: "Eindrucksvolles Handwerk, wenn du Platz im Aufgabegepäck und Polsterung hast.",
                        tradeoff: "Schwerer und zerbrechlich – gut gepolstert im Aufgabegepäck verstauen.",
                        packingNote: "Zerbrechlich: Um Schaumstoffbox bitten und von harten Kofferwänden fernhalten."
                    ),
                ]
            )
            if ceramic.titleZH != avoidingTitle { return ceramic }
        }

        if request.relation == .child {
            return LioShopGiftSuggestion(
                titleEN: "Panda or zodiac soft plush keychain",
                titleZH: "熊猫或生肖毛绒挂件",
                whyEN: "Durable for play and easy to clip onto a backpack.",
                whyZH: "耐揉耐拿，可直接挂在书包上日常使用。",
                tradeoffEN: "Slightly bulkier than flat sticker sets.",
                tradeoffZH: "比平面贴纸更蓬松，占一定行李空间。",
                packingNoteEN: "Soft, non-fragile, non-liquid — safe in carry-on.",
                packingNoteZH: "柔软不易碎且不含液体，可直接随身携带。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: false,
                budgetBand: request.budget,
                localizations: [
                    .french: LioShopGiftLocalizedText(
                        title: "Porte-clés peluche panda ou zodiaque",
                        why: "Résistant pour jouer et facile à accrocher à un sac à dos.",
                        tradeoff: "Un peu plus volumineux que des autocollants plats.",
                        packingNote: "Souple, non fragile, sans liquide — convient en cabine."
                    ),
                    .japanese: LioShopGiftLocalizedText(
                        title: "パンダ・干支のぬいぐるみキーホルダー",
                        why: "丈夫で扱いやすく、リュックに直接付けられます。",
                        tradeoff: "平らなシールセットより少しかさばります。",
                        packingNote: "柔らかく割れにくく液体もないため機内持ち込みに適しています。"
                    ),
                    .russian: LioShopGiftLocalizedText(
                        title: "Мягкий брелок панда или знак зодиака",
                        why: "Прочный для игр и удобно крепится на рюкзак.",
                        tradeoff: "Немного объёмнее плоского набора наклеек.",
                        packingNote: "Мягкий, не хрупкий, без жидкостей — подходит для ручной клади."
                    ),
                    .spanish: LioShopGiftLocalizedText(
                        title: "Llavero de peluche panda o zodiaco",
                        why: "Resistente para jugar y fácil de enganchar en la mochila.",
                        tradeoff: "Algo más voluminoso que las pegatinas planas.",
                        packingNote: "Suave, no frágil y sin líquidos: apto para equipaje de mano."
                    ),
                    .korean: LioShopGiftLocalizedText(
                        title: "판다·십이지신 봉제 인형 키링",
                        why: "튼튼해서 다루기 좋고 가방에 바로 달아 쓸 수 있습니다.",
                        tradeoff: "납작한 스티커 세트보다 부피가 조금 더 있습니다.",
                        packingNote: "부드럽고 깨지지 않으며 액체가 없어 기내 휴대에 무난합니다."
                    ),
                    .german: LioShopGiftLocalizedText(
                        title: "Weicher Panda- oder Tierkreis-Plüschanhänger",
                        why: "Robust zum Spielen und einfach am Rucksack zu befestigen.",
                        tradeoff: "Etwas voluminöser als flache Stickersets.",
                        packingNote: "Weich, unzerbrechlich, flüssigkeitsfrei – problemlos fürs Handgepäck."
                    ),
                ]
            )
        }

        let tote = LioShopGiftSuggestion(
            titleEN: "Canvas museum tote bag",
            titleZH: "博物馆帆布托特包",
            whyEN: "Practical for daily errands, foldable, and non-fragile across any luggage setup.",
            whyZH: "日常实用、可折叠且完全不易碎，几乎不挑行李方式。",
            tradeoffEN: "More casual look than boxed tea or silk keepsakes.",
            tradeoffZH: "风格偏休闲，正式礼赠感弱于丝巾或礼盒茶。",
            packingNoteEN: "Wash-labelled fabric, flat and lightweight for carry-on.",
            packingNoteZH: "看清洗涤说明即可，折叠后轻便省空间。",
            budgetHintEN: budgetLabel,
            budgetHintZH: budgetLabelZH,
            containsLiquid: false,
            isFragile: false,
            budgetBand: request.budget,
            localizations: [
                .french: LioShopGiftLocalizedText(
                    title: "Tote bag en toile de musée",
                    why: "Pratique au quotidien, pliable et non fragile quel que soit le bagage.",
                    tradeoff: "Style plus décontracté qu’un thé en coffret ou de la soie.",
                    packingNote: "Tissu avec étiquette de lavage, plat et léger en cabine."
                ),
                .japanese: LioShopGiftLocalizedText(
                    title: "ミュージアムのキャンバストートバッグ",
                    why: "普段使いしやすく、たためて割れにくいため荷物を選びません。",
                    tradeoff: "箱入りのお茶やスカーフに比べるとカジュアルな印象です。",
                    packingNote: "洗濯表示を確認しやすく、たたんで軽く持ち運べます。"
                ),
                .russian: LioShopGiftLocalizedText(
                    title: "Холщовая сумка-шопер из музея",
                    why: "Практична на каждый день, складывается и не бьётся в любом багаже.",
                    tradeoff: "Более повседневный вид, чем чай в коробке или шёлк.",
                    packingNote: "Ткань с ярлыком стирки, плоская и лёгкая для ручной клади."
                ),
                .spanish: LioShopGiftLocalizedText(
                    title: "Bolsa tote de lona de museo",
                    why: "Práctica para el día a día, plegable y no frágil en cualquier equipaje.",
                    tradeoff: "Estilo más informal que el té en caja o la seda.",
                    packingNote: "Tela con etiqueta de lavado, plana y ligera para cabina."
                ),
                .korean: LioShopGiftLocalizedText(
                    title: "박물관 캔버스 토트백",
                    why: "일상에서 실용적이고 접을 수 있어 어떤 수하물에도 잘 맞습니다.",
                    tradeoff: "상자 차나 실크 선물보다 캐주얼한 느낌입니다.",
                    packingNote: "세탁 라벨을 확인하기 쉽고 납작하고 가벼워 휴대가 편합니다."
                ),
                .german: LioShopGiftLocalizedText(
                    title: "Museums-Stoffbeutel aus Canvas",
                    why: "Praktisch für den Alltag, faltbar und unzerbrechlich für jedes Gepäck.",
                    tradeoff: "Legerer als Tee in der Geschenkbox oder Seidenaccessoires.",
                    packingNote: "Stoff mit Waschetikett, flach und leicht fürs Handgepäck."
                ),
            ]
        )
        if tote.titleZH != avoidingTitle { return tote }

        return LioShopGiftSuggestion(
            titleEN: "Sealed dry flower or oolong tea pouch",
            titleZH: "密封袋装花茶或乌龙干茶",
            whyEN: "Consumable alternative that avoids display clutter while staying dry and labelled.",
            whyZH: "偏向实用消耗品，不占摆放空间，购买前留意净含量与日期标签。",
            tradeoffEN: "Check the recipient’s caffeine preference before choosing.",
            tradeoffZH: "选购前留意收礼人是否习惯喝茶或对咖啡因敏感。",
            packingNoteEN: "Dry solid, no liquid, lightweight for carry-on.",
            packingNoteZH: "干态固体、无液体且轻便，手提托运均可。",
            budgetHintEN: budgetLabel,
            budgetHintZH: budgetLabelZH,
            containsLiquid: false,
            isFragile: false,
            budgetBand: request.budget,
            localizations: [
                .french: LioShopGiftLocalizedText(
                    title: "Sachet hermétique de thé fleuri ou oolong sec",
                    why: "Alternative consommable qui reste sèche, étiquetée et n’encombre pas.",
                    tradeoff: "Pensez à vérifier si la personne apprécie la caféine.",
                    packingNote: "Produit sec, sans liquide, léger en cabine."
                ),
                .japanese: LioShopGiftLocalizedText(
                    title: "密封パックの花茶・烏龍茶（乾燥）",
                    why: "飾る場所を取らない実用品で、乾燥・表示も確認しやすいです。",
                    tradeoff: "贈る相手のカフェインの好みをご確認ください。",
                    packingNote: "乾燥固形物で液体なし、軽量で持ち帰りやすいです。"
                ),
                .russian: LioShopGiftLocalizedText(
                    title: "Герметичный пакет цветочного чая или улуна",
                    why: "Расходный вариант, который не занимает место на полке и имеет чёткую маркировку.",
                    tradeoff: "Уточните, пьёт ли получатель чай с кофеином.",
                    packingNote: "Сухой продукт без жидкостей, лёгкий для ручной клади."
                ),
                .spanish: LioShopGiftLocalizedText(
                    title: "Bolsa sellada de té floral u oolong seco",
                    why: "Alternativa consumible, seca y etiquetada que no ocupa espacio decorativo.",
                    tradeoff: "Comprueba si la persona prefiere evitar la cafeína.",
                    packingNote: "Producto seco, sin líquidos y ligero para equipaje de mano."
                ),
                .korean: LioShopGiftLocalizedText(
                    title: "밀봉 포장 꽃차·우롱차(건조)",
                    why: "진열 공간을 차지하지 않는 실용품이며 건조 상태와 라벨 확인이 쉽습니다.",
                    tradeoff: "받는 사람의 카페인 취향을 먼저 확인하세요.",
                    packingNote: "건조 고체·무액체·경량으로 기내 휴대에 적합합니다."
                ),
                .german: LioShopGiftLocalizedText(
                    title: "Versiegelter Beutel Blüten- oder Oolong-Tee (trocken)",
                    why: "Verbrauchbares Geschenk ohne Deko-Ballast, trocken und klar beschriftet.",
                    tradeoff: "Prüfe vorab, ob die beschenkte Person Koffein verträgt.",
                    packingNote: "Trockenes Gut, flüssigkeitsfrei und leicht fürs Handgepäck."
                ),
            ]
        )
    }
}

/// Pure in-memory Shop state stored inside `LioScanModeDraft`.
/// Zero persistence: `LioScanSession.reset()` wipes every field, OCR line, reference screenshot, and gift state immediately.
struct LioShopDraft: Equatable, Sendable {
    var spec: LioShopItemSpec = .init()
    var ocrLines: [LioShopOCRLine] = []
    /// Optional 2nd reference screenshot picked from Photos for local side-by-side comparison. Never uploaded.
    var referenceImageData: Data?
    var giftRequest: LioShopGiftRequest = .init()
    var giftPlan: LioShopGiftPlan?
    var activeSubpanel: LioShopSubpanel = .details

    mutating func applyOCRLine(_ line: LioShopOCRLine, to key: LioShopSpecKey) {
        spec.setValue(line.text, for: key)
        if let index = ocrLines.firstIndex(where: { $0.id == line.id }) {
            ocrLines[index].isConfirmed = true
        }
        // User-selected OCR text still requires explicit comparison against screenshot 2 before matching.
        if spec.match(for: key) == .matched {
            spec.setMatch(.unknown, for: key)
        }
    }

    mutating func clearAll() {
        self = .init()
    }
}

/// Eight-language UI copy for `LioShopCompareView`, `LioShopInquirySheet`, and `LioShopGiftView`.
/// Kept in models so macOS unit tests verify all 8 languages. `zh` and `en` preserve existing copy verbatim.
enum LioShopCopy {
    static func detectedBarcodesTitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Detected barcodes (on device)"
        case .chinese: "本机识别到的条码"
        case .french: "Codes-barres détectés (sur l’appareil)"
        case .japanese: "検出したバーコード（端末内）"
        case .russian: "Найденные штрихкоды (на устройстве)"
        case .spanish: "Códigos de barras detectados (en el dispositivo)"
        case .korean: "감지된 바코드(기기 내)"
        case .german: "Erkannte Barcodes (auf dem Gerät)"
        }
    }

    static func noBarcodeFound(_ language: LioLanguage) -> String {
        switch language {
        case .english: "No barcode found on device. You can still enter specs and the store quote below."
        case .chinese: "本机未识别到条码，仍可在下方填写规格与店内报价。"
        case .french: "Aucun code-barres détecté sur l’appareil. Vous pouvez tout de même saisir les détails et le prix ci-dessous."
        case .japanese: "バーコードは見つかりませんでした。下の欄に仕様と店頭価格を入力できます。"
        case .russian: "Штрихкод не найден. Вы всё равно можете ввести характеристики и цену ниже."
        case .spanish: "No se detectó código de barras en el dispositivo. Igualmente puedes añadir detalles y precio abajo."
        case .korean: "기기에서 바코드를 찾지 못했습니다. 아래에 사양과 매장 가격을 직접 입력할 수 있습니다."
        case .german: "Auf dem Gerät wurde kein Barcode erkannt. Du kannst Daten und Ladenpreis trotzdem unten eingeben."
        }
    }

    static func detectedTextLinesTitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Detected text lines (unconfirmed)"
        case .chinese: "本机识别文字（未确认）"
        case .french: "Texte détecté (non confirmé)"
        case .japanese: "検出した文字行（未確認）"
        case .russian: "Распознанный текст (не подтверждён)"
        case .spanish: "Texto detectado (sin confirmar)"
        case .korean: "인식된 텍스트(미확인)"
        case .german: "Erkannte Textzeilen (unbestätigt)"
        }
    }

    static func rescanText(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Rescan text"
        case .chinese: "重新识字"
        case .french: "Relire le texte"
        case .japanese: "再スキャン"
        case .russian: "Сканировать снова"
        case .spanish: "Releer texto"
        case .korean: "다시 인식"
        case .german: "Text erneut scannen"
        }
    }

    static func scanSelection(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Scan selection"
        case .chinese: "识别选区"
        case .french: "Lire la zone"
        case .japanese: "選択範囲を読む"
        case .russian: "Сканировать область"
        case .spanish: "Leer selección"
        case .korean: "선택 영역 인식"
        case .german: "Auswahl scannen"
        }
    }

    static func noTextLinesDetected(_ language: LioLanguage) -> String {
        switch language {
        case .english: "No text lines detected yet. You can type the specs directly below."
        case .chinese: "暂未识别到文字行，可在下方直接输入规格。"
        case .french: "Aucune ligne de texte détectée. Vous pouvez saisir les détails directement ci-dessous."
        case .japanese: "まだ文字行が見つかっていません。下の欄に仕様を直接入力できます。"
        case .russian: "Строки текста пока не найдены. Вы можете ввести характеристики вручную ниже."
        case .spanish: "Aún no se detectaron líneas de texto. Puedes escribir los detalles directamente abajo."
        case .korean: "아직 인식된 텍스트가 없습니다. 아래에 사양을 직접 입력할 수 있습니다."
        case .german: "Noch keine Textzeilen erkannt. Du kannst die Daten direkt unten eintippen."
        }
    }

    static func tapOCRLineHint(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Tap a line to fill a field, then edit if needed. Recognized text isn’t confirmed automatically."
        case .chinese: "点选文字行填入对应规格并按需修正；识别文字不会自动视为已确认。"
        case .french: "Touchez une ligne pour remplir un champ puis corrigez si besoin. Le texte reconnu n’est pas confirmé automatiquement."
        case .japanese: "行をタップして欄に入れ、必要に応じて修正してください。認識文字は自動で確定されません。"
        case .russian: "Нажмите на строку, чтобы заполнить поле и при необходимости поправить. Текст не подтверждается автоматически."
        case .spanish: "Toca una línea para rellenar un campo y corrige si hace falta. El texto reconocido no se confirma solo."
        case .korean: "행을 눌러 항목에 넣은 뒤 필요하면 수정하세요. 인식된 글자는 자동으로 확정되지 않습니다."
        case .german: "Tippe auf eine Zeile, um ein Feld zu füllen, und passe sie bei Bedarf an. Erkannter Text gilt nicht automatisch als bestätigt."
        }
    }

    static func applied(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Applied"
        case .chinese: "已填入"
        case .french: "Appliqué"
        case .japanese: "反映済み"
        case .russian: "Добавлено"
        case .spanish: "Aplicado"
        case .korean: "입력됨"
        case .german: "Übernommen"
        }
    }

    static func itemCategory(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Item category"
        case .chinese: "商品类别"
        case .french: "Catégorie"
        case .japanese: "商品カテゴリー"
        case .russian: "Категория товара"
        case .spanish: "Categoría"
        case .korean: "상품 분류"
        case .german: "Artikelkategorie"
        }
    }

    static func storeQuoteCNY(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Store quote (CNY)"
        case .chinese: "店内报价（人民币）"
        case .french: "Prix en magasin (CNY)"
        case .japanese: "店頭価格（人民元）"
        case .russian: "Цена в магазине (CNY)"
        case .spanish: "Precio en tienda (CNY)"
        case .korean: "매장 가격(위안)"
        case .german: "Ladenpreis (CNY)"
        }
    }

    static func storeQuotePlaceholder(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Store quote in CNY (e.g. ¥128)"
        case .chinese: "店内报价（元，如 ¥128）"
        case .french: "Prix en CNY (ex. ¥128)"
        case .japanese: "店頭価格（元、例：¥128）"
        case .russian: "Цена в CNY (напр., ¥128)"
        case .spanish: "Precio en CNY (p. ej., ¥128)"
        case .korean: "매장 가격(위안, 예: ¥128)"
        case .german: "Ladenpreis in CNY (z. B. ¥128)"
        }
    }

    static func referenceCurrency(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Reference currency"
        case .chinese: "折算币种"
        case .french: "Devise de référence"
        case .japanese: "換算通貨"
        case .russian: "Валюта пересчёта"
        case .spanish: "Moneda de referencia"
        case .korean: "환산 통화"
        case .german: "Referenzwährung"
        }
    }

    static func convertedQuote(_ converted: String, date: String, language: LioLanguage) -> String {
        switch language {
        case .english: "≈ \(converted) (ECB \(date), reference only)"
        case .chinese: "≈ \(converted)（参考汇率 \(date)）"
        case .french: "≈ \(converted) (BCE \(date), à titre indicatif)"
        case .japanese: "≈ \(converted)（ECB 参考レート \(date)）"
        case .russian: "≈ \(converted) (ЕЦБ \(date), справочно)"
        case .spanish: "≈ \(converted) (BCE \(date), solo referencia)"
        case .korean: "≈ \(converted) (ECB 참고 환율 \(date))"
        case .german: "≈ \(converted) (EZB \(date), nur Richtwert)"
        }
    }

    static func noOfflineRates(_ language: LioLanguage) -> String {
        switch language {
        case .english: "No exchange-rate snapshot loaded offline. Open Currency Converter when online for reference rates."
        case .chinese: "当前未加载汇率快照；联网后可在汇率换算工具中查看参考汇率。"
        case .french: "Aucun taux de change hors ligne chargé. Ouvrez le convertisseur une fois en ligne pour des taux indicatifs."
        case .japanese: "オフラインのため為替レートが未取得です。オンライン時に通貨換算ツールで参考レートを確認できます。"
        case .russian: "Офлайн-снимок курса не загружен. Откройте конвертер валют в сети для справочного курса."
        case .spanish: "No hay tasas de cambio cargadas sin conexión. Abre el conversor con internet para ver tasas de referencia."
        case .korean: "오프라인 상태라 환율 정보가 없습니다. 온라인에서 환율 계산기를 열어 참고 환율을 확인하세요."
        case .german: "Offline sind keine Wechselkurse geladen. Öffne den Währungsrechner online für Richtkurse."
        }
    }

    static func chineseSearchPhrases(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Chinese search phrases"
        case .chinese: "中文检索词"
        case .french: "Mots-clés de recherche en chinois"
        case .japanese: "中国語検索フレーズ"
        case .russian: "Фразы для поиска на китайском"
        case .spanish: "Frases de búsqueda en chino"
        case .korean: "중국어 검색어"
        case .german: "Chinesische Suchbegriffe"
        }
    }

    static func emptyKeywordsHint(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Fill in brand, model, or barcode above to build copyable Chinese phrases."
        case .chinese: "在上方填入品牌、型号或条码后可生成一键复制的中文检索词。"
        case .french: "Renseignez la marque, le modèle ou le code-barres ci-dessus pour générer des expressions chinoises copiables."
        case .japanese: "上でブランド・型番・バーコードを入力すると、コピーできる中国語検索フレーズを作成できます。"
        case .russian: "Укажите бренд, модель или штрихкод выше, чтобы получить фразы на китайском для копирования."
        case .spanish: "Completa marca, modelo o código de barras arriba para crear frases chinas copiables."
        case .korean: "위에서 브랜드, 모델 또는 바코드를 입력하면 복사할 수 있는 중국어 검색어가 만들어집니다."
        case .german: "Gib oben Marke, Modell oder Barcode ein, um kopierbare chinesische Suchbegriffe zu erstellen."
        }
    }

    static func copied(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Copied"
        case .chinese: "已复制"
        case .french: "Copié"
        case .japanese: "コピー済み"
        case .russian: "Скопировано"
        case .spanish: "Copiado"
        case .korean: "복사됨"
        case .german: "Kopiert"
        }
    }

    static func copy(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Copy"
        case .chinese: "复制"
        case .french: "Copier"
        case .japanese: "コピー"
        case .russian: "Копировать"
        case .spanish: "Copiar"
        case .korean: "복사"
        case .german: "Kopieren"
        }
    }

    static func notesPlaceholder(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Notes (model, size, accessories)"
        case .chinese: "备注（型号、容量、配件）"
        case .french: "Notes (modèle, taille, accessoires)"
        case .japanese: "メモ（型番、容量、付属品）"
        case .russian: "Заметки (модель, объём, аксессуары)"
        case .spanish: "Notas (modelo, tamaño, accesorios)"
        case .korean: "메모(모델, 용량, 구성품)"
        case .german: "Notizen (Modell, Größe, Zubehör)"
        }
    }

    static func referenceSectionTitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Side-by-side reference screenshot"
        case .chinese: "参考截图对照（仅本机）"
        case .french: "Capture de référence côte à côte"
        case .japanese: "参考スクリーンショット比較（端末内のみ）"
        case .russian: "Скриншот для сравнения рядом"
        case .spanish: "Captura de referencia en paralelo"
        case .korean: "참고 스크린샷 나란히 비교(기기 내)"
        case .german: "Referenz-Screenshot im Direktvergleich"
        }
    }

    static func referenceSectionHint(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Pick a 2nd online screenshot to compare locally side by side. It is kept in memory only and never uploaded."
        case .chinese: "可从相册选取第 2 张线上参考截图进行本机并排对照；仅保存在内存中，绝不自动上传。"
        case .french: "Choisissez une 2e capture en ligne pour comparer localement côte à côte. Elle reste uniquement en mémoire et n’est jamais envoyée."
        case .japanese: "2枚目の参考スクリーンショットを選んで端末内で並べて比較できます。メモリ内のみで保持され、送信されません。"
        case .russian: "Выберите 2-й онлайн-скриншот для локального сравнения рядом. Он хранится только в памяти и не загружается."
        case .spanish: "Elige una 2.ª captura para comparar localmente en paralelo. Solo queda en memoria y nunca se sube."
        case .korean: "두 번째 참고 스크린샷을 골라 기기 안에서 나란히 비교하세요. 메모리에만 유지되며 업로드되지 않습니다."
        case .german: "Wähle einen zweiten Online-Screenshot für den lokalen Vergleich nebeneinander. Er bleibt nur im Arbeitsspeicher und wird nie hochgeladen."
        }
    }

    static func inStoreLabel(_ language: LioLanguage) -> String {
        switch language {
        case .english: "In store"
        case .chinese: "店内拍摄"
        case .french: "En magasin"
        case .japanese: "店頭写真"
        case .russian: "В магазине"
        case .spanish: "En tienda"
        case .korean: "매장 사진"
        case .german: "Im Geschäft"
        }
    }

    static func referenceLabel(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Reference"
        case .chinese: "参考截图"
        case .french: "Référence"
        case .japanese: "参考画像"
        case .russian: "Образец"
        case .spanish: "Referencia"
        case .korean: "참고 이미지"
        case .german: "Referenz"
        }
    }

    static func addReferenceScreenshot(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Add reference screenshot"
        case .chinese: "选择参考截图"
        case .french: "Ajouter une capture"
        case .japanese: "参考画像を追加"
        case .russian: "Добавить скриншот"
        case .spanish: "Añadir captura"
        case .korean: "참고 이미지 추가"
        case .german: "Referenz-Screenshot hinzufügen"
        }
    }

    static func changeScreenshot(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Change screenshot"
        case .chinese: "更换参考截图"
        case .french: "Changer la capture"
        case .japanese: "参考画像を変更"
        case .russian: "Заменить скриншот"
        case .spanish: "Cambiar captura"
        case .korean: "참고 이미지 변경"
        case .german: "Screenshot ändern"
        }
    }

    static func remove(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Remove"
        case .chinese: "移除"
        case .french: "Retirer"
        case .japanese: "削除"
        case .russian: "Удалить"
        case .spanish: "Quitar"
        case .korean: "제거"
        case .german: "Entfernen"
        }
    }

    static func referencePricePlaceholder(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Reference sample price in CNY (optional)"
        case .chinese: "参考样本价（元，选填）"
        case .french: "Prix de référence en CNY (facultatif)"
        case .japanese: "参考サンプル価格（元・任意）"
        case .russian: "Цена образца в CNY (необязательно)"
        case .spanish: "Precio de referencia en CNY (opcional)"
        case .korean: "참고 샘플 가격(위안, 선택)"
        case .german: "Referenzpreis in CNY (optional)"
        }
    }

    static func noneSelected(_ language: LioLanguage) -> String {
        switch language {
        case .english: "None"
        case .chinese: "未选"
        case .french: "Aucune"
        case .japanese: "未選択"
        case .russian: "Нет"
        case .spanish: "Ninguna"
        case .korean: "없음"
        case .german: "Keine"
        }
    }

    static func specChecklistTitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Check each spec against screenshot 2"
        case .chinese: "逐项核对规格"
        case .french: "Vérifiez chaque détail avec la capture 2"
        case .japanese: "2枚目の画像と各仕様を比較"
        case .russian: "Сверьте каждую характеристику со 2-м скриншотом"
        case .spanish: "Compara cada detalle con la captura 2"
        case .korean: "두 번째 이미지와 사양별 비교"
        case .german: "Jede Angabe mit Screenshot 2 prüfen"
        }
    }

    static func termsAndTimingTitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Store terms & departure timing"
        case .chinese: "税费、保修与离境时间"
        case .french: "Conditions en magasin et départ"
        case .japanese: "店頭条件と出発日程"
        case .russian: "Условия магазина и дата отъезда"
        case .spanish: "Condiciones y fecha de salida"
        case .korean: "매장 조건 및 출국 일정"
        case .german: "Ladenbedingungen & Abreisezeitpunkt"
        }
    }

    static func taxIncluded(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Tax included"
        case .chinese: "是否含税"
        case .french: "Taxes incluses"
        case .japanese: "税込かどうか"
        case .russian: "Налог включён"
        case .spanish: "Impuestos incluidos"
        case .korean: "세금 포함"
        case .german: "Inkl. Steuern"
        }
    }

    static func internationalWarranty(_ language: LioLanguage) -> String {
        switch language {
        case .english: "International warranty"
        case .chinese: "国际保修"
        case .french: "Garantie internationale"
        case .japanese: "国際保証"
        case .russian: "Международная гарантия"
        case .spanish: "Garantía internacional"
        case .korean: "국제 보증"
        case .german: "Internationale Garantie"
        }
    }

    static func officialInvoice(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Official invoice"
        case .chinese: "官方小票 / 发票"
        case .french: "Facture officielle"
        case .japanese: "公式レシート・領収書"
        case .russian: "Официальный счёт"
        case .spanish: "Factura oficial"
        case .korean: "공식 영수증·세금계산서"
        case .german: "Offizielle Rechnung"
        }
    }

    static func departureDateReadOnly(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Departure date (read-only)"
        case .chinese: "离境日期（只读）"
        case .french: "Date de départ (lecture seule)"
        case .japanese: "出発日（読み取り専用）"
        case .russian: "Дата отъезда (только чтение)"
        case .spanish: "Fecha de salida (solo lectura)"
        case .korean: "출국일(읽기 전용)"
        case .german: "Abreisedatum (schreibgeschützt)"
        }
    }

    static func notSet(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Not set"
        case .chinese: "未设置"
        case .french: "Non défini"
        case .japanese: "未設定"
        case .russian: "Не задано"
        case .spanish: "Sin definir"
        case .korean: "미설정"
        case .german: "Nicht festgelegt"
        }
    }

    static func checkArrivalToggle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Check an estimated arrival date"
        case .chinese: "核对预计收货日期"
        case .french: "Vérifier une date de livraison estimée"
        case .japanese: "到着予定日を確認する"
        case .russian: "Проверить дату доставки"
        case .spanish: "Revisar una fecha estimada de llegada"
        case .korean: "예상 도착일 확인하기"
        case .german: "Voraussichtliches Ankunftsdatum prüfen"
        }
    }

    static func estimatedArrival(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Estimated arrival"
        case .chinese: "预计收货"
        case .french: "Livraison estimée"
        case .japanese: "到着予定日"
        case .russian: "Ожидаемая доставка"
        case .spanish: "Llegada estimada"
        case .korean: "예상 도착일"
        case .german: "Voraussichtliche Ankunft"
        }
    }

    static func objectiveCheckpoints(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Objective checkpoints"
        case .chinese: "客观核对提示"
        case .french: "Points de contrôle objectifs"
        case .japanese: "確認ポイント"
        case .russian: "Объективные пункты проверки"
        case .spanish: "Puntos de revisión objetivos"
        case .korean: "객관적 확인 항목"
        case .german: "Objektive Prüfpunkte"
        }
    }

    static func showInquiryCard(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Show staff inquiry card"
        case .chinese: "生成店员询价卡"
        case .french: "Afficher la fiche pour le vendeur"
        case .japanese: "店員への確認カードを表示"
        case .russian: "Показать карточку для продавца"
        case .spanish: "Mostrar tarjeta para el vendedor"
        case .korean: "직원 문의 카드 보기"
        case .german: "Fragekarte fürs Personal zeigen"
        }
    }

    static func referenceLoadError(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Couldn’t load that screenshot."
        case .chinese: "无法加载该截图，请换一张重试。"
        case .french: "Impossible de charger cette capture."
        case .japanese: "このスクリーンショットを読み込めませんでした。"
        case .russian: "Не удалось загрузить этот скриншот."
        case .spanish: "No se pudo cargar esa captura."
        case .korean: "해당 스크린샷을 불러오지 못했습니다."
        case .german: "Dieser Screenshot konnte nicht geladen werden."
        }
    }

    static func inquirySheetTitle(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Ask store staff"
        case .chinese: "店员询价卡"
        case .french: "Demander au vendeur"
        case .japanese: "店員への確認カード"
        case .russian: "Спросить продавца"
        case .spanish: "Preguntar al vendedor"
        case .korean: "직원에게 문의"
        case .german: "Verkaufspersonal fragen"
        }
    }

    static func openFaceToFace(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Open Face to Face"
        case .chinese: "跳转面对面翻译"
        case .french: "Ouvrir Face à face"
        case .japanese: "対面翻訳を開く"
        case .russian: "Открыть диалог"
        case .spanish: "Abrir cara a cara"
        case .korean: "대면 번역 열기"
        case .german: "Gesprächsmodus öffnen"
        }
    }

    static func faceToFaceUnavailable(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Face to Face isn’t available in this build."
        case .chinese: "当前版本暂未开启面对面翻译。"
        case .french: "La traduction face à face n’est pas disponible dans cette version."
        case .japanese: "このバージョンでは対面翻訳を利用できません。"
        case .russian: "Режим диалога недоступен в этой сборке."
        case .spanish: "La traducción cara a cara no está disponible en esta versión."
        case .korean: "이 버전에서는 대면 번역을 사용할 수 없습니다."
        case .german: "Der Gesprächsmodus ist in dieser Version nicht verfügbar."
        }
    }

    static func giftWhoFor(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Who is it for?"
        case .chinese: "送给谁"
        case .french: "Pour qui ?"
        case .japanese: "誰に贈りますか？"
        case .russian: "Для кого?"
        case .spanish: "¿Para quién es?"
        case .korean: "누구에게 선물하나요?"
        case .german: "Für wen ist es?"
        }
    }

    static func giftBudget(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Budget"
        case .chinese: "预算档位"
        case .french: "Budget"
        case .japanese: "予算"
        case .russian: "Бюджет"
        case .spanish: "Presupuesto"
        case .korean: "예산"
        case .german: "Budget"
        }
    }

    static func giftPackingLimits(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Packing limits"
        case .chinese: "携带限制"
        case .french: "Contraintes bagages"
        case .japanese: "荷物の条件"
        case .russian: "Ограничения багажа"
        case .spanish: "Límites de equipaje"
        case .korean: "수하물 조건"
        case .german: "Gepäckvorgaben"
        }
    }

    static func giftSuggestButton(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Suggest 2 options"
        case .chinese: "生成首选与备选"
        case .french: "Proposer 2 idées"
        case .japanese: "2案を提案"
        case .russian: "Предложить 2 варианта"
        case .spanish: "Sugerir 2 opciones"
        case .korean: "2가지 추천 보기"
        case .german: "2 Optionen vorschlagen"
        }
    }

    static func giftClear(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Clear"
        case .chinese: "清空"
        case .french: "Effacer"
        case .japanese: "クリア"
        case .russian: "Очистить"
        case .spanish: "Borrar"
        case .korean: "지우기"
        case .german: "Leeren"
        }
    }

    static func giftPrimaryPick(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Primary pick"
        case .chinese: "首选"
        case .french: "Premier choix"
        case .japanese: "第一案"
        case .russian: "Основной вариант"
        case .spanish: "Opción principal"
        case .korean: "추천 1안"
        case .german: "Erste Wahl"
        }
    }

    static func giftAlternativePick(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Alternative (different tradeoff)"
        case .chinese: "备选（不同取舍）"
        case .french: "Alternative (autre compromis)"
        case .japanese: "別案（異なる特徴）"
        case .russian: "Альтернатива (иной компромисс)"
        case .spanish: "Alternativa (otro enfoque)"
        case .korean: "대안(다른 선택 기준)"
        case .german: "Alternative (anderer Schwerpunkt)"
        }
    }

    static func giftTradeoffLine(_ value: String, language: LioLanguage) -> String {
        switch language {
        case .english: "Tradeoff: \(value)"
        case .chinese: "取舍：\(value)"
        case .french: "Compromis : \(value)"
        case .japanese: "留意点：\(value)"
        case .russian: "Компромисс: \(value)"
        case .spanish: "Contrapartida: \(value)"
        case .korean: "고려할 점: \(value)"
        case .german: "Abwägung: \(value)"
        }
    }

    static func giftPackingLine(_ value: String, language: LioLanguage) -> String {
        switch language {
        case .english: "Packing: \(value)"
        case .chinese: "携带提示：\(value)"
        case .french: "Transport : \(value)"
        case .japanese: "持ち運び：\(value)"
        case .russian: "Перевозка: \(value)"
        case .spanish: "Equipaje: \(value)"
        case .korean: "휴대 팁: \(value)"
        case .german: "Transport: \(value)"
        }
    }
}
