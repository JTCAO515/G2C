import Foundation

// MARK: - Exhaustive 8-Language Localization for Live Pulse (#2969)

/// Complete 8-language string catalog (`en / zh-Hans / fr-FR / ja-JP / ru-RU / es / ko-KR / de-DE`).
/// Uses compiler-checked exhaustive switches over `LioLanguage` with zero binary `.text(en, zh)` fallbacks.
public enum LioLivePulseCopy: Sendable {
    public static func pick(
        _ language: LioLanguage,
        en: String,
        zh: String,
        fr: String,
        ja: String,
        ru: String,
        es: String,
        ko: String,
        de: String
    ) -> String {
        switch language {
        case .english: en
        case .chinese: zh
        case .french: fr
        case .japanese: ja
        case .russian: ru
        case .spanish: es
        case .korean: ko
        case .german: de
        }
    }

    // MARK: - Trust Badges & Attribution

    public static func verifiedThisWeek(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Verified by travelers this week",
            zh: "本周国际旅客实测",
            fr: "Vérifié par des voyageurs cette semaine",
            ja: "今週の旅行者による実測",
            ru: "Проверено путешественниками на этой неделе",
            es: "Verificado por viajeros esta semana",
            ko: "이번 주 여행자 실측 확인",
            de: "Diese Woche von Reisenden bestätigt"
        )
    }

    public static func travelerVerified30d(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Traveler-verified (30d)",
            zh: "近期旅客实测（30天）",
            fr: "Vérifié par des voyageurs (30 j)",
            ja: "旅行者による実測（30日）",
            ru: "Проверено путешественниками (30 дн.)",
            es: "Verificado por viajeros (30 d)",
            ko: "여행자 실측 확인 (30일)",
            de: "Von Reisenden bestätigt (30 T.)"
        )
    }

    public static func communityNonOfficialFootnote(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Community pulse · Non-official · Anonymous",
            zh: "社区实测微脉冲 · 非官方公告 · 零个人隐私",
            fr: "Pouls communautaire · Non officiel · Anonyme",
            ja: "コミュニティ実測・非公式・匿名",
            ru: "Пульс сообщества · Неофициально · Анонимно",
            es: "Pulso comunitario · No oficial · Anónimo",
            ko: "커뮤니티 실측 · 비공식 · 익명",
            de: "Community-Puls · Nicht offiziell · Anonym"
        )
    }

    public static func travelerReportsCount(_ count: Int, language: LioLanguage) -> String {
        let enUnit = LioPluralCategory.integer(count, for: .english) == .one ? "traveler" : "travelers"
        let frUnit = LioPluralCategory.integer(count, for: .french) == .one ? "voyageur" : "voyageurs"
        let esUnit = LioPluralCategory.integer(count, for: .spanish) == .one ? "viajero" : "viajeros"
        let deUnit = LioPluralCategory.integer(count, for: .german) == .one ? "Reisender" : "Reisende"
        let ruUnit: String = switch LioPluralCategory.integer(count, for: .russian) {
        case .one: "путешественник"
        case .few: "путешественника"
        case .zero, .two, .many, .other: "путешественников"
        }
        return pick(
            language,
            en: "\(count) \(enUnit)",
            zh: "\(count) 位旅客",
            fr: "\(count) \(frUnit)",
            ja: "\(count)名の旅行者",
            ru: "\(count) \(ruUnit)",
            es: "\(count) \(esUnit)",
            ko: "여행자 \(count)명",
            de: "\(count) \(deUnit)"
        )
    }

    // MARK: - 1-Tap Prompt Headers & Actions

    public static func promptQuestion(for signalType: LioLivePulseSignalType, language: LioLanguage) -> String {
        switch signalType {
        case .foreignCardOK:
            pick(
                language,
                en: "Did your foreign card work here?",
                zh: "这里的外卡支付顺畅吗？",
                fr: "Votre carte étrangère a-t-elle fonctionné ?",
                ja: "海外カードは使えましたか？",
                ru: "Сработала ли здесь зарубежная карта?",
                es: "¿Te funcionó tu tarjeta extranjera aquí?",
                ko: "여기에서 해외 카드가 잘 결제되었나요?",
                de: "Hat deine ausländische Karte hier funktioniert?"
            )
        case .queueBand:
            pick(
                language,
                en: "How long was the line just now?",
                zh: "刚刚现场排队大概多久？",
                fr: "Combien de temps avez-vous attendu ?",
                ja: "待ち時間はどのくらいでしたか？",
                ru: "Сколько заняла очередь сейчас?",
                es: "¿Cuánto tiempo fue la fila ahora?",
                ko: "방금 대기 시간은 어느 정도였나요?",
                de: "Wie lang war die Warteschlange gerade?"
            )
        case .passportGateSmooth:
            pick(
                language,
                en: "How was passport entry at the gate?",
                zh: "护照入园/闸机查验顺畅吗？",
                fr: "Comment s'est passé le contrôle du passeport ?",
                ja: "パスポートでの入場ゲートはどうでしたか？",
                ru: "Как прошёл проход по паспорту?",
                es: "¿Cómo fue la entrada con pasaporte?",
                ko: "여권 게이트 입장은 어땠나요?",
                de: "Wie lief der Einlass mit dem Reisepass?"
            )
        case .englishMenuAvailable:
            pick(
                language,
                en: "Did they have an English menu?",
                zh: "这家店有英文菜单吗？",
                fr: "Avaient-ils un menu en anglais ?",
                ja: "英語メニューはありましたか？",
                ru: "Было ли меню на английском?",
                es: "¿Tenían menú en inglés?",
                ko: "영문 메뉴가 있었나요?",
                de: "Gab es eine englische Speisekarte?"
            )
        case .venueUnexpectedlyClosed:
            pick(
                language,
                en: "Was this place open when you arrived?",
                zh: "到达时现场是否正常开放？",
                fr: "Le lieu était-il ouvert à votre arrivée ?",
                ja: "到着時、通常通り開いていましたか？",
                ru: "Место было открыто по приезде?",
                es: "¿Estaba abierto al llegar?",
                ko: "도착했을 때 정상 운영 중이었나요?",
                de: "War der Ort bei deiner Ankunft geöffnet?"
            )
        case .wifiOrSignalDeadZone:
            pick(
                language,
                en: "How was mobile signal or Wi-Fi inside?",
                zh: "现场手机信号或 Wi-Fi 如何？",
                fr: "Comment était le réseau ou le Wi-Fi sur place ?",
                ja: "現地の電波やWi-Fiはどうでしたか？",
                ru: "Как ловила связь или Wi-Fi внутри?",
                es: "¿Qué tal la señal móvil o el Wi-Fi adentro?",
                ko: "실내 모바일 신호나 Wi-Fi는 어땠나요?",
                de: "Wie war das Mobilfunk- oder WLAN-Signal drinnen?"
            )
        }
    }

    public static func shareCheckButton(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Share a 1-second check",
            zh: "1 秒分享现场实测",
            fr: "Partager un avis en 1 s",
            ja: "1秒で現地状況を共有",
            ru: "Поделиться за 1 секунду",
            es: "Compartir un chequeo en 1 s",
            ko: "1초 현장 확인 공유",
            de: "1-Sekunden-Check teilen"
        )
    }

    public static func thanksConfirmation(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Thanks · Shared anonymously",
            zh: "感谢 · 已匿名同步",
            fr: "Merci · Partagé anonymement",
            ja: "ありがとう・匿名で共有しました",
            ru: "Спасибо · Отправлено анонимно",
            es: "Gracias · Compartido de forma anónima",
            ko: "감사합니다 · 익명으로 공유됨",
            de: "Danke · Anonym geteilt"
        )
    }

    public static func queuedOfflineNotice(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Saved offline · Will sync when connected",
            zh: "已离线暂存 · 联网后自动匿名同步",
            fr: "Enregistré hors ligne · Synchronisation dès retour du réseau",
            ja: "オフライン保存・接続後に自動送信",
            ru: "Сохранено офлайн · Отправится при появлении сети",
            es: "Guardado sin conexión · Se enviará al reconectar",
            ko: "오프라인 저장됨 · 연결 시 자동 전송",
            de: "Offline gespeichert · Wird bei Verbindung gesendet"
        )
    }

    public static func undoAction(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Undo",
            zh: "撤销",
            fr: "Annuler",
            ja: "取り消す",
            ru: "Отменить",
            es: "Deshacer",
            ko: "실행 취소",
            de: "Rückgängig"
        )
    }

    public static func dismissAccessibilityLabel(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Dismiss quick check",
            zh: "关闭此次现场小问",
            fr: "Ignorer ce contrôle rapide",
            ja: "クイック確認を閉じる",
            ru: "Скрыть быстрый опрос",
            es: "Descartar verificación rápida",
            ko: "빠른 확인 닫기",
            de: "Schnellcheck schließen"
        )
    }

    // MARK: - 16 Compact Chip Labels (1-Tap Buttons)

    public static func chipLabel(for value: LioLivePulseSignalValue, language: LioLanguage) -> String {
        switch value {
        case .cardOK:
            pick(language, en: "Card OK", zh: "外卡可刷", fr: "Carte OK", ja: "カードOK", ru: "Карта ОК", es: "Tarjeta OK", ko: "카드 가능", de: "Karte OK")
        case .alipayWechatOnly:
            pick(language, en: "Alipay/WeChat", zh: "仅支付宝/微信", fr: "Alipay/WeChat", ja: "Alipay/WeChat", ru: "Alipay/WeChat", es: "Alipay/WeChat", ko: "알리/위챗만", de: "Alipay/WeChat")
        case .cardFailed:
            pick(language, en: "Card failed", zh: "外卡失败", fr: "Refusée", ja: "決済不可", ru: "Отказ карты", es: "Falló tarjeta", ko: "카드 실패", de: "Abgelehnt")
        case .lt15m:
            pick(language, en: "<15m", zh: "<15 分钟", fr: "<15 min", ja: "15分未満", ru: "<15 мин", es: "<15 min", ko: "15분 미만", de: "<15 Min.")
        case .m15To45m:
            pick(language, en: "15–45m", zh: "15–45 分钟", fr: "15–45 min", ja: "15〜45分", ru: "15–45 мин", es: "15–45 min", ko: "15–45분", de: "15–45 Min.")
        case .gt45m:
            pick(language, en: ">45m", zh: ">45 分钟", fr: ">45 min", ja: "45分超", ru: ">45 мин", es: ">45 min", ko: "45분 초과", de: ">45 Min.")
        case .directScanOK:
            pick(language, en: "Direct scan", zh: "护照直刷", fr: "Scan direct", ja: "直接スキャン", ru: "Скан паспорта", es: "Escaneo directo", ko: "직접 스캔", de: "Direkt-Scan")
        case .manualWindowNeeded:
            pick(language, en: "Manual lane", zh: "人工查验", fr: "Guichet manuel", ja: "有人窓口", ru: "Ручная стойка", es: "Ventanilla manual", ko: "유인 창구", de: "Schalter nötig")
        case .gateFriction:
            pick(language, en: "Gate delay", zh: "核验受阻", fr: "Ralentissement", ja: "ゲート混雑", ru: "Задержка", es: "Demora", ko: "입장 지연", de: "Verzögerung")
        case .available:
            pick(language, en: "English menu", zh: "有英文菜单", fr: "Menu anglais", ja: "英語メニュー", ru: "Меню на англ.", es: "Menú inglés", ko: "영문 메뉴", de: "Engl. Karte")
        case .pictureOrQROnly:
            pick(language, en: "QR / Photos", zh: "图文/扫码", fr: "QR / Photos", ja: "写真・QR", ru: "Фото / QR", es: "QR / Fotos", ko: "사진/QR", de: "QR / Bilder")
        case .chineseOnly:
            pick(language, en: "Chinese only", zh: "仅中文", fr: "Chinois seul", ja: "中国語のみ", ru: "Только кит.", es: "Solo chino", ko: "중국어만", de: "Nur Chinesisch")
        case .openConfirmed:
            pick(language, en: "Open", zh: "正常开放", fr: "Ouvert", ja: "営業中", ru: "Открыто", es: "Abierto", ko: "정상 운영", de: "Geöffnet")
        case .unexpectedlyClosed:
            pick(language, en: "Closed?", zh: "临时关闭", fr: "Fermé ?", ja: "臨時休業", ru: "Закрыто?", es: "¿Cerrado?", ko: "임시 휴관", de: "Geschlossen?")
        case .signalOK:
            pick(language, en: "Signal OK", zh: "信号正常", fr: "Réseau OK", ja: "電波良好", ru: "Связь ОК", es: "Señal OK", ko: "신호 양호", de: "Signal OK")
        case .weakOrDeadZone:
            pick(language, en: "Weak / Dead", zh: "信号死区", fr: "Zone blanche", ja: "電波弱い", ru: "Нет связи", es: "Sin señal", ko: "신호 약함", de: "Funkloch")
        }
    }

    // MARK: - Objective Neutral Pill Labels (Non-Defamatory Display Copy)

    public static func badgePillLabel(for value: LioLivePulseSignalValue, language: LioLanguage) -> String {
        switch value {
        case .cardOK:
            pick(language,
                 en: "Foreign cards verified OK",
                 zh: "外卡直刷顺畅",
                 fr: "Cartes étrangères acceptées",
                 ja: "海外カード決済OK",
                 ru: "Зарубежные карты принимаются",
                 es: "Tarjetas extranjeras aceptadas",
                 ko: "해외 카드 결제 가능",
                 de: "Ausländische Karten akzeptiert")
        case .alipayWechatOnly:
            pick(language,
                 en: "Alipay/WeChat OK (no physical card)",
                 zh: "可用支付宝/微信（实体外卡暂不可刷）",
                 fr: "Alipay/WeChat OK (pas de carte physique)",
                 ja: "Alipay/WeChat可（物理カード不可）",
                 ru: "Alipay/WeChat работают (без физ. карты)",
                 es: "Alipay/WeChat OK (sin tarjeta física)",
                 ko: "알리페이/위챗페이 가능 (실물카드 불가)",
                 de: "Alipay/WeChat OK (keine physische Karte)")
        case .cardFailed:
            pick(language,
                 en: "Foreign-card declines reported — prepare Alipay/WeChat",
                 zh: "近期有外卡刷卡受阻报告，请备好支付宝/微信",
                 fr: "Refus de cartes étrangères signalés — préparez Alipay/WeChat",
                 ja: "海外カード不可の報告あり・Alipay/WeChatをご用意ください",
                 ru: "Сообщалось об отказах карт — подготовьте Alipay/WeChat",
                 es: "Rechazos de tarjeta reportados — prepara Alipay/WeChat",
                 ko: "해외 카드 거절 제보 — 알리페이/위챗페이를 준비하세요",
                 de: "Kartenablehnungen gemeldet — Alipay/WeChat bereithalten")
        case .lt15m:
            pick(language,
                 en: "Queue <15m",
                 zh: "排队 <15 分钟",
                 fr: "File <15 min",
                 ja: "待ち時間 15分未満",
                 ru: "Очередь <15 мин",
                 es: "Fila <15 min",
                 ko: "대기 15분 미만",
                 de: "Wartezeit <15 Min.")
        case .m15To45m:
            pick(language,
                 en: "Queue 15–45m",
                 zh: "排队 15–45 分钟",
                 fr: "File 15–45 min",
                 ja: "待ち時間 15〜45分",
                 ru: "Очередь 15–45 мин",
                 es: "Fila 15–45 min",
                 ko: "대기 15–45분",
                 de: "Wartezeit 15–45 Min.")
        case .gt45m:
            pick(language,
                 en: "Queue >45m",
                 zh: "排队 >45 分钟",
                 fr: "File >45 min",
                 ja: "待ち時間 45分超",
                 ru: "Очередь >45 мин",
                 es: "Fila >45 min",
                 ko: "대기 45분 초과",
                 de: "Wartezeit >45 Min.")
        case .directScanOK:
            pick(language,
                 en: "Passport direct scan OK",
                 zh: "护照直刷闸机顺畅",
                 fr: "Scan direct du passeport OK",
                 ja: "パスポート直接スキャンOK",
                 ru: "Прямое сканирование паспорта работает",
                 es: "Escaneo directo de pasaporte OK",
                 ko: "여권 직접 스캔 원활",
                 de: "Direkter Pass-Scan funktioniert")
        case .manualWindowNeeded:
            pick(language,
                 en: "Use manual passport lane",
                 zh: "需走人工护照查验通道",
                 fr: "Utilisez le guichet passeport manuel",
                 ja: "有人パスポート窓口をご利用ください",
                 ru: "Используйте ручную стойку для паспортов",
                 es: "Usa la ventanilla manual de pasaporte",
                 ko: "유인 여권 확인 창구 이용 필요",
                 de: "Manuellen Passschalter nutzen")
        case .gateFriction:
            pick(language,
                 en: "Passport-lane friction reported — allow extra buffer",
                 zh: "近期有护照核验排队/异常报告，建议预留余量",
                 fr: "Ralentissements au contrôle passeport signalés — prévoyez une marge",
                 ja: "パスポート確認窓口の混雑報告あり・余裕を持ってお越しください",
                 ru: "Задержки на проверке паспортов — заложите запас времени",
                 es: "Demoras en control de pasaporte reportadas — deja margen extra",
                 ko: "여권 확인 지연 제보 — 여유 시간을 두고 방문하세요",
                 de: "Verzögerungen bei der Passkontrolle — Puffer einplanen")
        case .available:
            pick(language,
                 en: "English menu available",
                 zh: "提供英文菜单",
                 fr: "Menu en anglais disponible",
                 ja: "英語メニューあり",
                 ru: "Есть меню на английском",
                 es: "Menú en inglés disponible",
                 ko: "영문 메뉴 있음",
                 de: "Englische Speisekarte verfügbar")
        case .pictureOrQROnly:
            pick(language,
                 en: "Picture or QR menu only",
                 zh: "提供图文或扫码图册菜单",
                 fr: "Menu illustré ou QR uniquement",
                 ja: "写真・QRメニューのみ",
                 ru: "Только меню с фото или QR",
                 es: "Solo menú con fotos o QR",
                 ko: "사진/QR 메뉴만 제공",
                 de: "Nur Bild- oder QR-Speisekarte")
        case .chineseOnly:
            pick(language,
                 en: "Chinese-only menu — use Lio Menu Scan",
                 zh: "纯中文菜单，建议使用 Lio 拍菜单",
                 fr: "Menu en chinois uniquement — utilisez le scan Lio",
                 ja: "中国語メニューのみ・Lioメニュースキャンをご利用ください",
                 ru: "Меню только на китайском — используйте скан Lio",
                 es: "Solo menú en chino — usa el escáner de menú de Lio",
                 ko: "중국어 메뉴만 있음 — Lio 메뉴 스캔을 사용하세요",
                 de: "Nur chinesische Karte — Lio-Menü-Scan nutzen")
        case .openConfirmed:
            pick(language,
                 en: "Open confirmed by travelers",
                 zh: "旅客现场确认正常开放",
                 fr: "Ouverture confirmée sur place",
                 ja: "通常営業を確認済み",
                 ru: "Открытие подтверждено на месте",
                 es: "Apertura confirmada en el lugar",
                 ko: "정상 운영 현장 확인됨",
                 de: "Öffnung vor Ort bestätigt")
        case .unexpectedlyClosed:
            pick(language,
                 en: "Unexpected closure reported — verify official status",
                 zh: "近期有临时闭馆报告，出发前请核对官方公告",
                 fr: "Fermeture imprévue signalée — vérifiez le statut officiel",
                 ja: "臨時休業の報告あり・公式情報をご確認ください",
                 ru: "Сообщалось о закрытии — проверьте официальный статус",
                 es: "Cierre inesperado reportado — verifica el estado oficial",
                 ko: "임시 휴관 제보 — 출발 전 공식 안내를 확인하세요",
                 de: "Unerwartete Schließung gemeldet — offiziellen Status prüfen")
        case .signalOK:
            pick(language,
                 en: "Mobile/Wi-Fi signal OK",
                 zh: "现场信号正常",
                 fr: "Réseau mobile/Wi-Fi correct",
                 ja: "通信・Wi-Fi状態良好",
                 ru: "Связь и Wi-Fi в норме",
                 es: "Señal móvil/Wi-Fi normal",
                 ko: "모바일/Wi-Fi 신호 양호",
                 de: "Mobilfunk-/WLAN-Signal OK")
        case .weakOrDeadZone:
            pick(language,
                 en: "Weak signal reported — save ShowCard offline",
                 zh: "现场信号较弱，建议提前离线保存出示卡",
                 fr: "Signal faible signalé — enregistrez la ShowCard hors ligne",
                 ja: "電波が弱い報告あり・ShowCardをオフライン保存推奨",
                 ru: "Слабая связь — сохраните ShowCard офлайн",
                 es: "Señal débil reportada — guarda la ShowCard sin conexión",
                 ko: "신호 약함 제보 — ShowCard를 오프라인 저장하세요",
                 de: "Schwaches Signal gemeldet — ShowCard offline speichern")
        }
    }

    // MARK: - Privacy Controls (Me -> Privacy)

    public static func privacyToggleTitle(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Live Pulse 1-tap prompts",
            zh: "行中 1 秒实测小问（Live Pulse）",
            fr: "Invites rapides Live Pulse",
            ja: "Live Pulse 1秒チェック通知",
            ru: "Быстрые опросы Live Pulse",
            es: "Avisos rápidos de Live Pulse",
            ko: "Live Pulse 1초 확인 알림",
            de: "Live Pulse 1-Tap-Hinweise"
        )
    }

    public static func resetAnonymousIDTitle(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Reset Live Pulse anonymous ID",
            zh: "重置 Live Pulse 匿名去重标识",
            fr: "Réinitialiser l'ID anonyme Live Pulse",
            ja: "Live Pulse 匿名IDをリセット",
            ru: "Сбросить анонимный ID Live Pulse",
            es: "Restablecer ID anónimo de Live Pulse",
            ko: "Live Pulse 익명 ID 재설정",
            de: "Anonyme Live-Pulse-ID zurücksetzen"
        )
    }

    public static func medicalEmergencyFootnote(_ language: LioLanguage) -> String {
        let hotline = LioLivePulseFeature.chinaMedicalEmergencyHotline
        return pick(
            language,
            en: "Non-diagnostic info only · China medical emergency: \(hotline)",
            zh: "仅限客观设施信息，不构成诊疗建议 · 中国医疗急救：\(hotline)",
            fr: "Infos non médicales uniquement · Urgences médicales en Chine : \(hotline)",
            ja: "非医療情報のみ・中国の救急電話：\(hotline)",
            ru: "Только справочная информация · Скорая помощь в Китае: \(hotline)",
            es: "Solo información no clínica · Emergencia médica en China: \(hotline)",
            ko: "비의료 참고 정보 · 중국 응급 의료 전화: \(hotline)",
            de: "Nur nicht-medizinische Infos · Medizinischer Notruf in China: \(hotline)"
        )
    }
}
