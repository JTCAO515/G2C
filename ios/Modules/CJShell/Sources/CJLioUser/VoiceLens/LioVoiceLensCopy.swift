import Foundation

/// Full 8-language localized string container (en / zh-Hans / fr-FR / ja-JP / ru-RU / es / ko-KR / de-DE).
/// Zero binary English/Chinese `.text(en, zh)` calls anywhere in `VoiceLens/`.
public struct LioVoiceLensText: Equatable, Hashable, Sendable {
    public let en: String
    public let zh: String
    public let fr: String
    public let ja: String
    public let ru: String
    public let es: String
    public let ko: String
    public let de: String

    public init(
        en: String,
        zh: String,
        fr: String,
        ja: String,
        ru: String,
        es: String,
        ko: String,
        de: String
    ) {
        self.en = en
        self.zh = zh
        self.fr = fr
        self.ja = ja
        self.ru = ru
        self.es = es
        self.ko = ko
        self.de = de
    }

    public func localized(_ language: LioLanguage) -> String {
        language.pick(en: en, zh: zh, fr: fr, ja: ja, ru: ru, es: es, ko: ko, de: de)
    }

    public var allValues: [String] {
        [en, zh, fr, ja, ru, es, ko, de]
    }
}

public enum LioVoiceLensCopy {
    // MARK: - Three-Track Voice Status Pills & Notices

    public static func trackBadge(_ track: LioVoiceTrack, _ language: LioLanguage) -> String {
        switch track {
        case .track1QwenOmni:
            return language.pick(
                en: "Live · Fast Track",
                zh: "实时同传 · 极速轨",
                fr: "Direct · Voie rapide",
                ja: "リアルタイム・高速",
                ru: "Эфир · Быстрый",
                es: "En vivo · Rápido",
                ko: "실시간 · 고속",
                de: "Live · Schnell"
            )
        case .track2GeminiLive:
            return language.pick(
                en: "Live · Global",
                zh: "实时同传 · 全球备轨",
                fr: "Direct · Global",
                ja: "リアルタイム・海外",
                ru: "Эфир · Глобал",
                es: "En vivo · Global",
                ko: "실시간 · 글로벌",
                de: "Live · Global"
            )
        case .track3OnDevice:
            return language.pick(
                en: "Offline · $0",
                zh: "本机离线 · ¥0",
                fr: "Hors ligne · 0 $",
                ja: "オフライン · $0",
                ru: "Офлайн · $0",
                es: "Sin conexión · $0",
                ko: "오프라인 · $0",
                de: "Offline · 0 $"
            )
        }
    }

    public static func trackTakeoverNotice(_ reason: LioVoiceTrackSwitchReason, _ language: LioLanguage) -> String {
        switch reason {
        case .initialConnect:
            return language.pick(
                en: "Live street interpreter ready.",
                zh: "街头低延迟双向同传已就绪。",
                fr: "Interprète vocal de rue prêt.",
                ja: "ストリート同時通訳の準備完了。",
                ru: "Уличный синхронный переводчик готов.",
                es: "Intérprete de calle en vivo listo.",
                ko: "현장 실시간 양방향 통역 준비 완료.",
                de: "Live-Straßendolmetscher bereit."
            )
        case .captivePortal1800ms:
            return language.pick(
                en: "Slow or captive Wi-Fi detected (1.8s breaker) — switched to $0 on-device interpreter.",
                zh: "检测到假在线或弱网（1.8 秒熔断），已无缝接管本机免费离线同传。",
                fr: "Wi-Fi captif ou lent détecté (1,8 s) — passage à l’interprète hors ligne gratuit.",
                ja: "認証待ち・低速回線を検知（1.8秒遮断）— 無料の端末オフライン通訳へ切替。",
                ru: "Обнаружен слабый или портальный Wi-Fi (1,8 с) — включён офлайн-перевод на устройстве.",
                es: "Wi-Fi cautivo o lento detectado (1,8 s): cambio al intérprete gratuito sin conexión.",
                ko: "가짜 연결 또는 저속 Wi-Fi 감지(1.8초 차단) — 무료 기기 오프라인 통역으로 전환.",
                de: "Anmelde- oder langsames WLAN erkannt (1,8 s) – Wechsel zum kostenlosen Offline-Dolmetscher."
            )
        case .networkOffline:
            return language.pick(
                en: "No signal — running $0 on-device offline interpreter.",
                zh: "当前无网络，已启用本机免费离线同传。",
                fr: "Aucun réseau — interprète hors ligne sur appareil actif (0 $).",
                ja: "圏外のため、無料の端末オフライン通訳で動作中です。",
                ru: "Нет сети — работает бесплатный офлайн-перевод на устройстве.",
                es: "Sin señal: funcionando con intérprete gratuito sin conexión.",
                ko: "신호 없음 — 무료 기기 오프라인 통역으로 실행 중입니다.",
                de: "Kein Empfang – kostenloser Offline-Dolmetscher aktiv."
            )
        case .handshakeTimeout1800ms:
            return language.pick(
                en: "Cloud connect exceeded 1.8s — handling this turn on-device.",
                zh: "云端连接超过 1.8 秒，本轮已由本机离线引擎即时承接。",
                fr: "Connexion cloud > 1,8 s — tour pris en charge sur l’appareil.",
                ja: "クラウド接続が1.8秒超過 — この発話を端末側で処理しています。",
                ru: "Подключение к облаку > 1,8 с — эта реплика переводится на устройстве.",
                es: "Conexión en la nube > 1,8 s: atendiendo este turno en el dispositivo.",
                ko: "클라우드 연결 1.8초 초과 — 이번 발화를 기기에서 즉시 처리합니다.",
                de: "Cloud-Verbindung > 1,8 s – dieser Abschnitt läuft direkt auf dem Gerät."
            )
        case .budgetOrQuotaFallback:
            return language.pick(
                en: "Daily cloud live limit reached — continuing free on-device.",
                zh: "云端实时额度已达上限，已自动切换本机免费离线模式继续对话。",
                fr: "Quota cloud quotidien atteint — poursuite gratuite hors ligne.",
                ja: "本日のクラウド枠に達しました — 無料のオフライン通訳で継続します。",
                ru: "Дневной облачный лимит исчерпан — продолжение бесплатно офлайн.",
                es: "Límite diario en la nube alcanzado: continuando gratis sin conexión.",
                ko: "일일 클라우드 한도 도달 — 무료 기기 오프라인 통역으로 이어갑니다.",
                de: "Tägliches Cloud-Limit erreicht – kostenlose Offline-Fortsetzung aktiv."
            )
        case .upstreamFailoverTrack2:
            return language.pick(
                en: "Switched smoothly to Global Backup voice track.",
                zh: "已平滑切换至全球实时备轨。",
                fr: "Bascule fluide vers le canal vocal mondial de secours.",
                ja: "グローバル予備音声トラックへスムーズに切り替えました。",
                ru: "Выполнен плавный переход на глобальный резервный канал.",
                es: "Cambio fluido al canal global de respaldo.",
                ko: "글로벌 예비 실시간 음성 트랙으로 부드럽게 전환했습니다.",
                de: "Nahtlos auf den globalen Backup-Sprachkanal umgeschaltet."
            )
        case .cloudRecovered:
            return language.pick(
                en: "Fast cloud track recovered.",
                zh: "极速实时同传主轨已恢复。",
                fr: "Voie cloud rapide rétablie.",
                ja: "高速クラウド通訳が復旧しました。",
                ru: "Быстрый облачный канал восстановлен.",
                es: "Canal rápido en la nube restablecido.",
                ko: "고속 클라우드 통역 주 트랙이 복구되었습니다.",
                de: "Schneller Cloud-Kanal wiederhergestellt."
            )
        }
    }

    // MARK: - Street Voice Controls & Scenes

    public static func sceneTitle(_ scene: LioVoiceScene, _ language: LioLanguage) -> String {
        switch scene {
        case .restaurant:
            return language.pick(
                en: "Dining",
                zh: "餐厅点菜",
                fr: "Restaurant",
                ja: "食事・注文",
                ru: "Ресторан",
                es: "Restaurante",
                ko: "식당 주문",
                de: "Restaurant"
            )
        case .hotel:
            return language.pick(
                en: "Hotel",
                zh: "酒店入住",
                fr: "Hôtel",
                ja: "ホテル",
                ru: "Отель",
                es: "Hotel",
                ko: "호텔 체크인",
                de: "Hotel"
            )
        case .transport:
            return language.pick(
                en: "Transit",
                zh: "交通买票",
                fr: "Transports",
                ja: "交通・切符",
                ru: "Транспорт",
                es: "Transporte",
                ko: "교통·티켓",
                de: "Verkehr"
            )
        case .street:
            return language.pick(
                en: "Street",
                zh: "街头问路",
                fr: "Rue",
                ja: "街・道案内",
                ru: "Улица",
                es: "Calle",
                ko: "길 묻기",
                de: "Straße"
            )
        }
    }

    public static func vadModeLabel(_ mode: LioVoiceVADMode, _ language: LioLanguage) -> String {
        switch mode {
        case .semanticVAD:
            return language.pick(
                en: "Hands-Free VAD",
                zh: "免手自动收音",
                fr: "Mains libres",
                ja: "ハンズフリー",
                ru: "Авто-захват",
                es: "Manos libres",
                ko: "핸즈프리 자동",
                de: "Freisprechen"
            )
        case .tapToLock:
            return language.pick(
                en: "Hold to Talk",
                zh: "极噪按住说",
                fr: "Appuyer pour parler",
                ja: "長押しで話す",
                ru: "Удерживать",
                es: "Mantener",
                ko: "길게 눌러 말하기",
                de: "Halten zum Sprechen"
            )
        }
    }

    public static func highNoiseSuggestion(_ language: LioLanguage) -> String {
        language.pick(
            en: "Noisy environment (>75 dB) — switch to Hold to Talk for cleaner pickup.",
            zh: "周围较嘈杂（>75 dB），建议切换「按住说」防误触发。",
            fr: "Lieu bruyant (>75 dB) — passe en « Appuyer pour parler ».",
            ja: "周囲が騒がしいです（75dB超）— 「長押しで話す」を推奨。",
            ru: "Шумно (>75 дБ) — переключись на режим удержания кнопки.",
            es: "Ambiente ruidoso (>75 dB): cambia a Mantener para hablar.",
            ko: "주변 소음이 큽니다(>75dB) — 길게 눌러 말하기 전환을 권장합니다.",
            de: "Laute Umgebung (>75 dB) – für bessere Erkennung auf Halten wechseln."
        )
    }

    public static func silenceStandbyLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Paused after 12s silence (zero billing)",
            zh: "静默 12 秒已自动休眠（不计费）",
            fr: "En pause après 12 s de silence (0 frais)",
            ja: "12秒無音のため自動休止（課金停止）",
            ru: "Пауза после 12 с тишины (без списания)",
            es: "En pausa tras 12 s de silencio (sin costo)",
            ko: "12초 무음으로 자동 절전 대기(과금 중지)",
            de: "Nach 12 s Stille pausiert (keine Kosten)"
        )
    }

    public static func showCardButton(_ language: LioLanguage) -> String {
        language.pick(
            en: "Show Fullscreen",
            zh: "全屏亮屏出示",
            fr: "Afficher en grand",
            ja: "全画面で見せる",
            ru: "На весь экран",
            es: "Mostrar grande",
            ko: "전체화면 보여주기",
            de: "Vollbild zeigen"
        )
    }

    public static func allergyCardShortcut(_ language: LioLanguage) -> String {
        language.pick(
            en: "Show Allergy Card (On-Device)",
            zh: "亮过敏卡（仅本机）",
            fr: "Carte allergie (appareil)",
            ja: "アレルギーカード（端末内）",
            ru: "Карта аллергий (локально)",
            es: "Tarjeta alergia (local)",
            ko: "알레르기 카드(기기 내)",
            de: "Allergiekarte (lokal)"
        )
    }

    public static func aiDisclosureBadge(_ language: LioLanguage) -> String {
        language.pick(
            en: "AI Interpreter",
            zh: "AI 同传",
            fr: "IA Interprète",
            ja: "AI 通訳",
            ru: "ИИ-перевод",
            es: "IA Intérprete",
            ko: "AI 통역",
            de: "KI-Dolmetscher"
        )
    }

    // MARK: - Live Lens Privacy Gate & Stability Copy

    public static func liveLensTitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "Visual Live Lens",
            zh: "实景镜头 Live Lens",
            fr: "Objectif Live Lens",
            ja: "ビジュアル Live Lens",
            ru: "Камера Live Lens",
            es: "Lente en vivo",
            ko: "비주얼 라이브 렌즈",
            de: "Visual Live Lens"
        )
    }

    public static func privacyBlockBanner(_ reason: LioLiveLensPrivacyBlockReason, _ language: LioLanguage) -> String {
        switch reason {
        case .faceTooLarge:
            return language.pick(
                en: "Close face detected — cloud upload blocked to protect privacy. Use offline mode.",
                zh: "检测到近景人脸，为保护隐私已拦截上传；请改用端侧离线模式。",
                fr: "Visage proche détecté — envoi cloud bloqué pour protéger la vie privée.",
                ja: "近距離の顔を検出したためクラウド送信を遮断しました。オフラインをご利用ください。",
                ru: "Обнаружено лицо крупным планом — загрузка в облако заблокирована.",
                es: "Rostro cercano detectado: subida a la nube bloqueada por privacidad.",
                ko: "근접 얼굴이 감지되어 개인정보 보호를 위해 업로드를 차단했습니다.",
                de: "Gesicht im Nahbereich erkannt – Cloud-Upload zum Datenschutz blockiert."
            )
        case .licensePlate:
            return language.pick(
                en: "License plate detected — cloud upload blocked for privacy.",
                zh: "检测到车牌号，为保护隐私已拦截云端上传。",
                fr: "Plaque d’immatriculation détectée — envoi cloud bloqué.",
                ja: "ナンバープレートを検出したためクラウド送信を遮断しました。",
                ru: "Обнаружен номер автомобиля — отправка в облако заблокирована.",
                es: "Matrícula detectada: subida a la nube bloqueada por privacidad.",
                ko: "차량 번호판이 감지되어 클라우드 업로드를 차단했습니다.",
                de: "Kfz-Kennzeichen erkannt – Cloud-Upload zum Datenschutz blockiert."
            )
        case .passportMRZ, .chineseID, .bankCard:
            return language.pick(
                en: "Passport, ID, or bank card detected — upload blocked for privacy. Use on-device offline mode.",
                zh: "检测到护照、身份证或银行卡，为保护隐私已拦截上传；如需翻译请用端侧离线模式。",
                fr: "Passeport, pièce d’identité ou carte bancaire détecté — envoi bloqué. Utilise le mode hors ligne.",
                ja: "パスポート・身分証・銀行カードを検出したため送信を遮断しました。オフラインをご利用ください。",
                ru: "Обнаружены паспорт, ID или банковская карта — загрузка заблокирована.",
                es: "Pasaporte, ID o tarjeta bancaria detectados: subida bloqueada por privacidad.",
                ko: "여권·신분증·은행카드가 감지되어 업로드를 차단했습니다. 기기 오프라인 모드를 이용하세요.",
                de: "Reisepass, Ausweis oder Bankkarte erkannt – Upload blockiert. Bitte Offline-Modus nutzen."
            )
        case .detectorUnavailable, .invalidROI, .exifPresent:
            return language.pick(
                en: "Privacy check did not pass — staying in $0 on-device offline mode.",
                zh: "端侧隐私核验未通过，已保持本机免费离线模式。",
                fr: "Vérification de confidentialité incomplète — maintien en mode hors ligne gratuit.",
                ja: "端末プライバシー検査未通過のため、無料のオフラインモードを維持します。",
                ru: "Проверка приватности не пройдена — остаёмся в бесплатном офлайн-режиме.",
                es: "Verificación de privacidad incompleta: permaneciendo en modo sin conexión gratuito.",
                ko: "기기 개인정보 검사를 통과하지 못해 무료 오프라인 모드를 유지합니다.",
                de: "Datenschutzprüfung nicht bestanden – kostenloser Offline-Modus bleibt aktiv."
            )
        }
    }

    // MARK: - QR Anti-Confusion, Allergens, Hidden Charges & OTC (ADR-0018 §2.4)

    public static func qrCapsuleTitle(_ kind: LioLiveLensQRKind, _ language: LioLanguage) -> String {
        switch kind {
        case .wechatMiniOrOrder:
            return language.pick(
                en: "WeChat Mini Program / Table Order QR — open in WeChat",
                zh: "微信点餐/小程序码 · 请用微信扫码打开",
                fr: "QR WeChat (commande/mini-app) — ouvrir dans WeChat",
                ja: "WeChat注文・ミニプログラムQR — WeChatで開く",
                ru: "QR WeChat (заказ / мини-приложение) — открой в WeChat",
                es: "QR de WeChat (pedido/miniapp): ábrelo en WeChat",
                ko: "위챗 주문/미니프로그램 QR — WeChat에서 열기",
                de: "WeChat-Bestell-/Miniapp-QR – in WeChat öffnen"
            )
        case .alipayPayOrOrder:
            return language.pick(
                en: "Alipay Pay / Order QR — open in Alipay",
                zh: "支付宝收款/点餐码 · 请用支付宝扫码打开",
                fr: "QR Alipay (paiement/commande) — ouvrir dans Alipay",
                ja: "Alipay決済・注文QR — Alipayで開く",
                ru: "QR Alipay (оплата / заказ) — открой в Alipay",
                es: "QR de Alipay (pago/pedido): ábrelo en Alipay",
                ko: "알리페이 결제/주문 QR — Alipay에서 열기",
                de: "Alipay-Zahlungs-/Bestell-QR – in Alipay öffnen"
            )
        case .railway12306:
            return language.pick(
                en: "Official 12306 China Railway QR",
                zh: "中国铁路 12306 官方二维码",
                fr: "QR officiel China Railway 12306",
                ja: "中国鉄道12306公式QR",
                ru: "Официальный QR China Railway 12306",
                es: "QR oficial de China Railway 12306",
                ko: "중국철도 12306 공식 QR",
                de: "Offizieller China-Railway-12306-QR"
            )
        case .sfExpressParcel:
            return language.pick(
                en: "SF Express Waybill QR (Luggage / Parcel)",
                zh: "顺丰速运运单码（行李/寄件）",
                fr: "QR bordereau SF Express",
                ja: "SF Express送り状QR（荷物配送）",
                ru: "QR накладной SF Express",
                es: "QR de envío SF Express",
                ko: "순펑택배(SF Express) 운송장 QR",
                de: "SF-Express-Paketschein-QR"
            )
        case .officialAttractionDirect:
            return language.pick(
                en: "Official Venue Booking QR (Direct Channel · Zero Commission)",
                zh: "官方场馆预约直通码（零返佣官方渠道）",
                fr: "QR officiel du site (canal direct · 0 commission)",
                ja: "公式施設予約QR（直通・手数料ゼロ）",
                ru: "Официальный QR музея/объекта (без комиссии)",
                es: "QR oficial del recinto (canal directo · 0 comisión)",
                ko: "공식 명소 예약 QR(직접 채널 · 수수료 없음)",
                de: "Offizieller Einlass-QR (Direktkanal · 0 % Provision)"
            )
        case .retailEAN13:
            return language.pick(
                en: "Retail Product Barcode (EAN-13) · Neutral Check & 11% Tax Refund",
                zh: "零售商品条码（EAN-13）· 中立核验与 11% 离境退税参考",
                fr: "Code-barres produit (EAN-13) · Détaxe 11 %",
                ja: "商品バーコード（EAN-13）・11%免税計算対応",
                ru: "Штрихкод товара (EAN-13) · расчёт tax-free 11%",
                es: "Código de barras (EAN-13) · reembolso fiscal 11 %",
                ko: "소매 상품 바코드(EAN-13) · 11% 출국 세금환급 참고",
                de: "Produkt-Barcode (EAN-13) · 11-%-Steuererstattung"
            )
        case .unknownQR:
            return language.pick(
                en: "QR Code detected — verify source before opening",
                zh: "已识别二维码，打开前请确认来源",
                fr: "QR détecté — vérifie la source avant ouverture",
                ja: "QRコードを検出 — 開く前に提供元を確認",
                ru: "QR-код распознан — проверь источник",
                es: "QR detectado: verifica la fuente antes de abrir",
                ko: "QR 코드 감지 — 열기 전에 출처를 확인하세요",
                de: "QR-Code erkannt – Quelle vor dem Öffnen prüfen"
            )
        }
    }

    public static func allergenAntiGuarantee(_ language: LioLanguage) -> String {
        language.pick(
            en: "Risk hint only — never a guarantee of allergen-free safety. Always verify with restaurant staff.",
            zh: "仅为过敏风险提醒，绝不保证“不含/安全”。后厨可能交叉污染，请务必向店员确认。",
            fr: "Indication de risque uniquement, sans garantie d’absence d’allergène. Vérifie avec le personnel.",
            ja: "リスク目安であり安全保証ではありません。必ず店員へご確認ください。",
            ru: "Только предупреждение о риске, без гарантии безопасности. Уточняй у персонала.",
            es: "Solo aviso de riesgo; nunca garantiza ausencia de alérgenos. Consulta al personal.",
            ko: "위험 안내일 뿐 알레르겐 미함유를 보장하지 않습니다. 반드시 직원에게 확인하세요.",
            de: "Nur Risikohinweis, keine Garantie für Allergenfreiheit. Immer beim Personal nachfragen."
        )
    }

    public static func localDrugAllergyConflictBanner(_ language: LioLanguage) -> String {
        language.pick(
            en: "Possible match with your on-device drug allergy record — confirm with a licensed pharmacist or doctor.",
            zh: "与您本机记录的药物过敏信息可能存在冲突，请务必向执业药师或医生确认。",
            fr: "Conflit possible avec ton profil d’allergie médicamenteuse local — confirme avec un pharmacien.",
            ja: "端末記録の薬剤アレルギーと衝突する可能性があります — 必ず薬剤師・医師に確認してください。",
            ru: "Возможное совпадение с локальной записью об аллергии на лекарства — уточни у фармацевта.",
            es: "Posible conflicto con tu registro local de alergias a medicamentos: confirma con un farmacéutico.",
            ko: "기기 내 약물 알레르기 기록과 충돌 가능성이 있습니다 — 반드시 약사·의사에게 확인하세요.",
            de: "Möglicher Konflikt mit Ihrem lokalen Medikamentenallergie-Eintrag – bitte Apotheker/Arzt fragen."
        )
    }

    public static func otcNonClinicalDisclaimer(_ language: LioLanguage) -> String {
        language.pick(
            en: "Physical box marks only — not medical advice, diagnosis, prescription, or dosage guidance. Consult a licensed pharmacist or doctor (China emergency: 120).",
            zh: "仅提取药盒物理包装标识，不构成医疗诊断、处方或剂量建议。服药前请咨询执业药师或医生（中国急救：120）。",
            fr: "Marquages physiques uniquement — ni diagnostic, ni ordonnance, ni posologie. Consulte un pharmacien ou médecin (urgences : 120).",
            ja: "外箱の物理表示のみです。診断・処方・用量助言ではありません。必ず薬剤師または医師にご相談ください（救急：120）。",
            ru: "Только физические отметки упаковки — не диагноз, не рецепт и не дозировка. Обратись к фармацевту или врачу (скорая: 120).",
            es: "Solo marcas físicas del envase; no es diagnóstico, receta ni dosis. Consulta a un farmacéutico o médico (emergencias: 120).",
            ko: "포장 물리 표기만 표시하며 진단·처방·복용량 조언이 아닙니다. 반드시 약사·의사에게 확인하세요(응급: 120).",
            de: "Nur physische Packungsmerkmale – keine Diagnose, Verordnung oder Dosierung. Apotheker/Arzt fragen (Notruf: 120)."
        )
    }

    public static func otcDoNotSwallowWarning(_ language: LioLanguage) -> String {
        language.pick(
            en: "DO NOT SWALLOW — External-use safety warning on packaging. Never ingest; confirm with a pharmacist.",
            zh: "严禁口服 — 外用安全警示标识，切勿吞服！请出示药盒向执业药师确认。",
            fr: "NE PAS AVALER — Avertissement d’usage externe sur la boîte. Confirme avec un pharmacien.",
            ja: "内服厳禁 — 外用の安全警告表示です。絶対に飲まず薬剤師に確認してください。",
            ru: "НЕ ГЛОТАТЬ — Предупреждение для наружного средства. Уточни у фармацевта.",
            es: "NO INGERIR — Advertencia de uso externo en el envase. Confirma con un farmacéutico.",
            ko: "복용 금지 — 외용 안전 경고 표기입니다. 절대 삼키지 말고 약사에게 확인하세요.",
            de: "NICHT EINNEHMEN — Sicherheitshinweis für äußerliche Anwendung. Bitte in der Apotheke klären."
        )
    }

    public static func otcMedicalRedlineBlockedBanner(_ language: LioLanguage) -> String {
        language.pick(
            en: "Dosage, diagnosis, or prescription wording was blocked for safety. Show the box directly to a licensed pharmacist or doctor (China emergency: 120).",
            zh: "出于安全保护，已拦截剂量、诊断或处方类内容；请直接出示药盒咨询执业药师或医生（中国急救：120）。",
            fr: "Contenu de posologie, diagnostic ou ordonnance bloqué par sécurité. Montre la boîte à un pharmacien ou médecin (urgences : 120).",
            ja: "安全のため用量・診断・処方表現を遮断しました。外箱を直接薬剤師または医師へご提示ください（救急：120）。",
            ru: "Формулировки дозировки, диагноза или рецепта заблокированы ради безопасности. Покажи упаковку фармацевту или врачу (скорая: 120).",
            es: "Se bloqueó texto de dosis, diagnóstico o receta por seguridad. Muestra la caja a un farmacéutico o médico (emergencias: 120).",
            ko: "안전을 위해 복용량·진단·처방 문구를 차단했습니다. 약 상자를 약사 또는 의사에게 직접 보여주세요(응급: 120).",
            de: "Dosierungs-, Diagnose- oder Rezeptangaben wurden aus Sicherheitsgründen blockiert. Bitte die Packung Apotheker oder Arzt zeigen (Notruf: 120)."
        )
    }

    public static func otcPrivacyBlockedBanner(_ language: LioLanguage) -> String {
        language.pick(
            en: "Sensitive document or personal ID detected on frame — blocked to protect privacy.",
            zh: "画面中检测到证件或个人敏感信息，为保护隐私已拦截显示。",
            fr: "Document sensible détecté — bloqué pour protéger ta vie privée.",
            ja: "個人情報・書類を検出したためプライバシー保護のため遮断しました。",
            ru: "Обнаружены личные документы — заблокировано для защиты приватности.",
            es: "Documento sensible detectado: bloqueado para proteger tu privacidad.",
            ko: "민감한 신분·문서 정보가 감지되어 개인정보 보호를 위해 차단했습니다.",
            de: "Sensible Ausweis- oder Personendaten erkannt – zum Datenschutz blockiert."
        )
    }

    public static let otcPharmacistShowCardZH =
        "您好，请帮我核对这盒药的通用名、主要成分、适用人群与注意事项，不要给我自行推荐处方药。谢谢！"
}
