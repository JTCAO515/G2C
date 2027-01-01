import Foundation

/// Immutable 8-language text bundle for Call Lio (`en / zh / fr / ja / ru / es / ko / de`).
/// Enforces 100% 8-language parity at compile time with zero binary `.text(en, zh)` calls.
public struct LioCallLioText: Equatable, Hashable, Sendable {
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

    public func text(_ language: LioLanguage) -> String {
        language.pick(en: en, zh: zh, fr: fr, ja: ja, ru: ru, es: es, ko: ko, de: de)
    }

    public var allValues: [String] {
        [en, zh, fr, ja, ru, es, ko, de]
    }
}

/// Complete 8-language copy catalog for Call Lio (Stage 1 / Stage 2 / Stage 3 / Summary Card / Voice Packs).
///
/// Compliance invariants:
/// - Zero misleading promises of boundless/infinite calling.
/// - Zero clinical diagnosis, medication dosage, VPN, or GFW language.
/// - Zero web checkout steering (Apple 3.1.1).
/// - SOS (110/120/Consulate) is explicitly permanent and free at zero balance.
public enum LioCallLioCopy {
    // MARK: - Top Bar & Core Entry

    public static let callLioTitle = LioCallLioText(
        en: "Call Lio",
        zh: "语音呼叫 Lio",
        fr: "Appeler Lio",
        ja: "Lio に音声通話",
        ru: "Позвонить Lio",
        es: "Llamar a Lio",
        ko: "Lio 음성 통화",
        de: "Lio anrufen"
    )

    public static let minimizeCapsuleLabel = LioCallLioText(
        en: "Minimize",
        zh: "收起胶囊",
        fr: "Réduire",
        ja: "最小化",
        ru: "Свернуть",
        es: "Minimizar",
        ko: "최소화",
        de: "Minimieren"
    )

    public static let sosPermanentlyFreeLabel = LioCallLioText(
        en: "SOS · Free",
        zh: "SOS 永久免费",
        fr: "SOS · Gratuit",
        ja: "SOS・常時無料",
        ru: "SOS · Бесплатно",
        es: "SOS · Gratis",
        ko: "SOS · 상시 무료",
        de: "SOS · Kostenlos"
    )

    public static let remainingMinutesAccessibility = LioCallLioText(
        en: "Remaining voice time",
        zh: "剩余语音时长",
        fr: "Temps vocal restant",
        ja: "残り通話時間",
        ru: "Остаток минут",
        es: "Tiempo de voz restante",
        ko: "남은 음성 시간",
        de: "Verbleibende Sprachzeit"
    )

    // MARK: - Track, Network & Billing Micro-Indicators

    public static let trackQwenLabel = LioCallLioText(
        en: "Qwen Live",
        zh: "Qwen 实时轨",
        fr: "Qwen Direct",
        ja: "Qwen ライブ",
        ru: "Qwen Live",
        es: "Qwen en vivo",
        ko: "Qwen 라이브",
        de: "Qwen Live"
    )

    public static let trackGeminiLabel = LioCallLioText(
        en: "Gemini Backup",
        zh: "Gemini 备轨",
        fr: "Relais Gemini",
        ja: "Gemini 予備",
        ru: "Резерв Gemini",
        es: "Respaldo Gemini",
        ko: "Gemini 예비",
        de: "Gemini-Backup"
    )

    public static let trackOfflineLabel = LioCallLioText(
        en: "Offline Local",
        zh: "端侧离线保底",
        fr: "Local hors ligne",
        ja: "オフライン端末",
        ru: "Офлайн-режим",
        es: "Local sin conexión",
        ko: "오프라인 기기",
        de: "Lokal offline"
    )

    public static let weakNetworkIndicator = LioCallLioText(
        en: "Weak signal",
        zh: "弱网波动",
        fr: "Signal faible",
        ja: "電波が弱い",
        ru: "Слабый сигнал",
        es: "Señal débil",
        ko: "신호 약함",
        de: "Schwaches Netz"
    )

    public static let billingPausedIndicator = LioCallLioText(
        en: "Billing paused",
        zh: "查库/重连暂停计费",
        fr: "Décompte en pause",
        ja: "確認中・課金一時停止",
        ru: "Списание на паузе",
        es: "Cobro en pausa",
        ko: "확인 중 · 과금 일시중지",
        de: "Abrechnung pausiert"
    )

    public static let halfRateStandbyIndicator = LioCallLioText(
        en: "Half-rate standby",
        zh: "半价待机中",
        fr: "Veille demi-tarif",
        ja: "半額待機中",
        ru: "Ожидание 0,5×",
        es: "Espera a mitad",
        ko: "반값 대기 중",
        de: "Halbpreis-Standby"
    )

    // MARK: - Lio Bust 4-State Captions

    public static let avatarListening = LioCallLioText(
        en: "Listening…",
        zh: "正在倾听…",
        fr: "À l’écoute…",
        ja: "聞いています…",
        ru: "Слушаю…",
        es: "Escuchando…",
        ko: "듣고 있어요…",
        de: "Hört zu…"
    )

    public static let avatarThinking = LioCallLioText(
        en: "Checking official facts…",
        zh: "正在核对官方资料…",
        fr: "Vérification officielle…",
        ja: "公式情報を確認中…",
        ru: "Проверяю факты…",
        es: "Verificando datos oficiales…",
        ko: "공식 정보 확인 중…",
        de: "Prüft offizielle Infos…"
    )

    public static let avatarSpeaking = LioCallLioText(
        en: "Speaking",
        zh: "正在为你解答",
        fr: "En train de répondre",
        ja: "回答しています",
        ru: "Отвечаю",
        es: "Hablando",
        ko: "답변 중",
        de: "Spricht"
    )

    public static let avatarAwaitingConfirmation = LioCallLioText(
        en: "Waiting for your confirmation",
        zh: "等待你确认卡片内容",
        fr: "En attente de votre confirmation",
        ja: "確認をお待ちしています",
        ru: "Ожидаю подтверждения",
        es: "Esperando tu confirmación",
        ko: "확인 대기 중",
        de: "Wartet auf deine Bestätigung"
    )

    // MARK: - Audio Routes & Pickup Controls

    public static let routeSpeaker = LioCallLioText(
        en: "Speaker",
        zh: "扬声器",
        fr: "Haut-parleur",
        ja: "スピーカー",
        ru: "Динамик",
        es: "Altavoz",
        ko: "스피커",
        de: "Lautsprecher"
    )

    public static let routeEarpiece = LioCallLioText(
        en: "Earpiece",
        zh: "听筒",
        fr: "Écouteur",
        ja: "受話口",
        ru: "Разговорный",
        es: "Auricular",
        ko: "수화기",
        de: "Hörer"
    )

    public static let routeBluetooth = LioCallLioText(
        en: "Bluetooth",
        zh: "蓝牙",
        fr: "Bluetooth",
        ja: "Bluetooth",
        ru: "Bluetooth",
        es: "Bluetooth",
        ko: "블루투스",
        de: "Bluetooth"
    )

    public static let muteLabel = LioCallLioText(
        en: "Mute",
        zh: "静音",
        fr: "Muet",
        ja: "ミュート",
        ru: "Без звука",
        es: "Silenciar",
        ko: "음소거",
        de: "Stumm"
    )

    public static let unmuteLabel = LioCallLioText(
        en: "Unmute",
        zh: "取消静音",
        fr: "Réactiver",
        ja: "ミュート解除",
        ru: "Включить",
        es: "Activar voz",
        ko: "음소거 해제",
        de: "Ton an"
    )

    public static let hangUpLabel = LioCallLioText(
        en: "End call",
        zh: "挂断",
        fr: "Raccrocher",
        ja: "終了",
        ru: "Завершить",
        es: "Colgar",
        ko: "통화 종료",
        de: "Auflegen"
    )

    public static let handsFreeModeLabel = LioCallLioText(
        en: "Hands-free",
        zh: "免提全双工",
        fr: "Mains libres",
        ja: "ハンズフリー",
        ru: "Свободные руки",
        es: "Manos libres",
        ko: "핸즈프리",
        de: "Freisprechen"
    )

    public static let holdToTalkModeLabel = LioCallLioText(
        en: "Hold to Talk",
        zh: "按住说",
        fr: "Maintenir pour parler",
        ja: "押して話す",
        ru: "Удерживайте",
        es: "Mantén para hablar",
        ko: "눌러서 말하기",
        de: "Halten zum Sprechen"
    )

    public static let holdToTalkPressPrompt = LioCallLioText(
        en: "Press & hold to speak",
        zh: "按住说话，松开发送",
        fr: "Maintenez pour parler",
        ja: "押しながら話してください",
        ru: "Удерживайте и говорите",
        es: "Mantén pulsado para hablar",
        ko: "누른 상태로 말씀하세요",
        de: "Gedrückt halten zum Sprechen"
    )

    // MARK: - Anti-Burn & Street Noise Guardrails

    public static let noisyStreetBanner = LioCallLioText(
        en: "Noisy street detected — switch to Hold to Talk for clearer audio & saved minutes →",
        zh: "环境较吵，一键切「按住说」更准更省时长 →",
        fr: "Rue bruyante — passez en « Maintenir pour parler » pour économiser vos minutes →",
        ja: "周囲が騒がしいです。「押して話す」に切替えると正確で時間も節約できます →",
        ru: "Шумно вокруг — переключитесь на «Удерживайте», чтобы сэкономить минуты →",
        es: "Calle ruidosa: cambia a «Mantén para hablar» para ahorrar minutos →",
        ko: "주변이 시끄럽습니다. ‘눌러서 말하기’로 전환하면 더 정확하고 시간이 절약됩니다 →",
        de: "Laute Umgebung — wechsle zu „Halten zum Sprechen“, um Minuten zu sparen →"
    )

    public static let standby30sBanner = LioCallLioText(
        en: "Quiet for 30s — switched to half-rate standby to protect your minutes.",
        zh: "连续 30 秒静默，已切入半价待机态以节省语音时长。",
        fr: "30 s de silence — passage en veille demi-tarif pour préserver vos minutes.",
        ja: "30秒間無音のため、通話時間を節約する半額待機モードに切替えました。",
        ru: "30 с тишины — включён режим ожидания 0,5× для экономии минут.",
        es: "30 s en silencio: modo espera a mitad de tarifa para ahorrar minutos.",
        ko: "30초간 조용하여 시간을 절약하는 반값 대기 모드로 전환했습니다.",
        de: "30 s Stille — in den Halbpreis-Standby gewechselt, um Minuten zu sparen."
    )

    public static let autoHangup60sNotice = LioCallLioText(
        en: "Call ended automatically after 60s of silence to protect your balance.",
        zh: "连续 60 秒无操作，已自动挂断并释放会话以保护剩余时长。",
        fr: "Appel terminé automatiquement après 60 s de silence pour préserver votre solde.",
        ja: "60秒間操作がなかったため、残り時間を守るため自動で終了しました。",
        ru: "Звонок завершён после 60 с тишины, чтобы сохранить ваши минуты.",
        es: "Llamada finalizada tras 60 s de silencio para proteger tus minutos.",
        ko: "60초간 입력이 없어 남은 시간을 보호하기 위해 자동 종료했습니다.",
        de: "Anruf nach 60 s Stille automatisch beendet, um dein Guthaben zu schützen."
    )

    public static let balanceExhaustedNotice = LioCallLioText(
        en: "Voice minutes reached 00:00. Emergency SOS (110/120/Consulate) stays permanently free; top up anytime with a one-time Voice Pack.",
        zh: "语音时长已用完（00:00）。SOS 急救求助（110/120/使领馆）永久免费不受影响；可随时按需加购语音包。",
        fr: "Minutes vocales épuisées (00:00). Le bouton SOS (110/120/Consulat) reste toujours gratuit ; ajoutez un pack vocal à tout moment.",
        ja: "通話時間が00:00になりました。緊急SOS（110/120/領事館）は常時無料のままです。必要時に音声パックを追加できます。",
        ru: "Голосовые минуты исчерпаны (00:00). Экстренный SOS (110/120/консульство) всегда бесплатен; можно докупить пакет минут.",
        es: "Tus minutos de voz llegaron a 00:00. SOS (110/120/Consulado) sigue siempre gratis; recarga cuando quieras con un paquete de voz.",
        ko: "음성 시간이 00:00에 도달했습니다. 긴급 SOS(110/120/영사관)는 상시 무료이며, 필요 시 음성 팩을 충전할 수 있습니다.",
        de: "Sprachminuten aufgebraucht (00:00). SOS (110/120/Konsulat) bleibt dauerhaft kostenlos; lade jederzeit ein Sprachpaket nach."
    )

    public static let privacyNoRawAudioBadge = LioCallLioText(
        en: "No voice recordings saved",
        zh: "不保留语音录音",
        fr: "Aucun enregistrement vocal conservé",
        ja: "生音声データは一切保存しません",
        ru: "Сырое аудио не сохраняется",
        es: "Sin guardar audio sin procesar",
        ko: "원본 녹음 파일 저장 안 함",
        de: "Kein Rohaudio gespeichert"
    )

    // MARK: - Stage 2 Synced Visual Cards

    public static let swipeDownToStage1Hint = LioCallLioText(
        en: "Swipe down to return to Lio",
        zh: "下拉回到全屏 Lio 舞台",
        fr: "Glissez vers le bas pour revenir à Lio",
        ja: "下にスワイプして Lio 画面へ戻る",
        ru: "Потяните вниз, чтобы вернуться к Lio",
        es: "Desliza hacia abajo para volver a Lio",
        ko: "아래로 내려 Lio 화면으로 돌아가기",
        de: "Nach unten wischen, um zu Lio zurückzukehren"
    )

    public static let cardOfficialKnowledgeTag = LioCallLioText(
        en: "Verified Official Info",
        zh: "官方知识卡",
        fr: "Source officielle vérifiée",
        ja: "公式確認情報",
        ru: "Проверенные факты",
        es: "Información oficial",
        ko: "공식 확인 정보",
        de: "Geprüfte offizielle Infos"
    )

    public static let cardTicketReleaseTag = LioCallLioText(
        en: "Official Ticket Release · 0% Commission",
        zh: "官方放票规则 · 零返佣",
        fr: "Billetterie officielle · 0 % commission",
        ja: "公式チケット案内・手数料ゼロ",
        ru: "Официальные билеты · 0% комиссии",
        es: "Entradas oficiales · 0 % comisión",
        ko: "공식 예매 안내 · 수수료 0%",
        de: "Offizieller Ticketverkauf · 0 % Provision"
    )

    public static let cardShowCardTag = LioCallLioText(
        en: "Show to Locals",
        zh: "中文大字出示卡",
        fr: "Carte à montrer",
        ja: "現地提示カード",
        ru: "Карта для показа",
        es: "Tarjeta para mostrar",
        ko: "현지 제시 카드",
        de: "Vorzeigekarte"
    )

    public static let cardTripDraftTag = LioCallLioText(
        en: "Trip Draft · Tap to Confirm",
        zh: "待确认行程草稿 · 需手动确认",
        fr: "Brouillon d’itinéraire · Confirmation requise",
        ja: "旅程案・タップして確定",
        ru: "Черновик маршрута · Подтвердите",
        es: "Borrador de viaje · Confirmar",
        ko: "일정 초안 · 확인 필요",
        de: "Reiseentwurf · Bestätigung nötig"
    )

    public static let confirmTripDraftButton = LioCallLioText(
        en: "Confirm & Save to Trip",
        zh: "确认写入行程",
        fr: "Confirmer et enregistrer",
        ja: "確認して旅程に反映",
        ru: "Подтвердить и сохранить",
        es: "Confirmar y guardar",
        ko: "확인 후 일정에 반영",
        de: "Bestätigen & speichern"
    )

    public static let discardTripDraftButton = LioCallLioText(
        en: "Discard",
        zh: "暂不修改",
        fr: "Ignorer",
        ja: "破棄する",
        ru: "Отменить",
        es: "Descartar",
        ko: "취소",
        de: "Verwerfen"
    )

    public static let tripDraftConfirmedBadge = LioCallLioText(
        en: "Confirmed",
        zh: "已确认写入",
        fr: "Confirmé",
        ja: "反映済み",
        ru: "Подтверждено",
        es: "Confirmado",
        ko: "반영됨",
        de: "Bestätigt"
    )

    public static let tripDraftDiscardedBadge = LioCallLioText(
        en: "Discarded",
        zh: "已忽略",
        fr: "Ignoré",
        ja: "破棄済み",
        ru: "Отменено",
        es: "Descartado",
        ko: "취소됨",
        de: "Verworfen"
    )

    public static let speakMandarinButton = LioCallLioText(
        en: "Speak Mandarin",
        zh: "普通话朗读",
        fr: "Lire en mandarin",
        ja: "中国語で読み上げ",
        ru: "Озвучить на китайском",
        es: "Leer en mandarín",
        ko: "중국어 음성 재생",
        de: "Auf Mandarin vorlesen"
    )

    public static let showLargeFullscreenButton = LioCallLioText(
        en: "Show Fullscreen",
        zh: "大字展示给对方看",
        fr: "Afficher en grand",
        ja: "大きく表示",
        ru: "Показать крупно",
        es: "Mostrar en grande",
        ko: "큰 화면으로 보기",
        de: "Groß anzeigen"
    )

    public static let openOfficialLinkButton = LioCallLioText(
        en: "Open Official Page",
        zh: "打开官方页面",
        fr: "Ouvrir la page officielle",
        ja: "公式サイトを開く",
        ru: "Открыть официальный сайт",
        es: "Abrir sitio oficial",
        ko: "공식 페이지 열기",
        de: "Offizielle Seite öffnen"
    )

    // MARK: - Stage 3 Capsule & Hangup Single Collapsible Call Summary Card

    public static let capsuleExpandHint = LioCallLioText(
        en: "Tap to return to Call Lio",
        zh: "轻点展开语音通话",
        fr: "Touchez pour revenir à l’appel",
        ja: "タップして通話画面に戻る",
        ru: "Нажмите, чтобы вернуться к звонку",
        es: "Toca para volver a la llamada",
        ko: "탭하여 통화 화면으로 돌아가기",
        de: "Tippen, um zum Anruf zurückzukehren"
    )

    public static let summaryCardTitle = LioCallLioText(
        en: "Call Lio Summary",
        zh: "Lio 通话纪要",
        fr: "Résumé d’appel Lio",
        ja: "Lio 通話サマリー",
        ru: "Итоги звонка Lio",
        es: "Resumen de llamada con Lio",
        ko: "Lio 통화 요약",
        de: "Lio-Anrufzusammenfassung"
    )

    public static let summaryConfirmedChangesHeading = LioCallLioText(
        en: "Confirmed trip updates",
        zh: "已确认的行程变更",
        fr: "Modifications d’itinéraire confirmées",
        ja: "確定した旅程の変更",
        ru: "Подтверждённые изменения маршрута",
        es: "Cambios confirmados del viaje",
        ko: "확정된 일정 변경",
        de: "Bestätigte Reiseänderungen"
    )

    public static let summaryOfficialCardsHeading = LioCallLioText(
        en: "Linked official cards",
        zh: "关联官方卡片",
        fr: "Cartes officielles liées",
        ja: "関連公式カード",
        ru: "Связанные официальные карточки",
        es: "Tarjetas oficiales vinculadas",
        ko: "연결된 공식 카드",
        de: "Verknüpfte offizielle Karten"
    )

    public static let summaryTranscriptToggle = LioCallLioText(
        en: "Text transcript",
        zh: "展开完整文字转写",
        fr: "Transcription texte",
        ja: "文字起こしを表示",
        ru: "Текстовая расшифровка",
        es: "Transcripción de texto",
        ko: "텍스트 기록 보기",
        de: "Texttranskript anzeigen"
    )

    public static let summaryNoTranscript = LioCallLioText(
        en: "No spoken transcript recorded in this call.",
        zh: "本次通话未产生文字转写。",
        fr: "Aucune transcription vocale pour cet appel.",
        ja: "この通話の音声文字起こしはありません。",
        ru: "Текстовая расшифровка отсутствует.",
        es: "No se registró transcripción en esta llamada.",
        ko: "이번 통화에는 음성 기록이 없습니다.",
        de: "Für diesen Anruf liegt kein Transkript vor."
    )

    // MARK: - StoreKit 2 Consumable Voice Top-Up Packs

    public static let topUpMinutesButton = LioCallLioText(
        en: "Add Voice Minutes",
        zh: "加购语音时长",
        fr: "Ajouter des minutes",
        ja: "通話時間を追加",
        ru: "Добавить минуты",
        es: "Añadir minutos de voz",
        ko: "음성 시간 충전",
        de: "Sprachminuten aufladen"
    )

    public static let voicePackSectionTitle = LioCallLioText(
        en: "Call Lio Voice Packs",
        zh: "Call Lio 语音时长加购包",
        fr: "Packs vocaux Call Lio",
        ja: "Call Lio 音声パック",
        ru: "Пакеты минут Call Lio",
        es: "Paquetes de voz Call Lio",
        ko: "Call Lio 음성 팩",
        de: "Call Lio Sprachpakete"
    )

    public static let voicePackSectionSubtitle = LioCallLioText(
        en: "One-time App Store top-up packs that never expire. Used only after free trial and Trip Pass minutes. No auto-renewal.",
        zh: "一次性 App Store 加购包，永不过期。系统优先消耗体验与通行证赠送时长，不自动续费。",
        fr: "Recharges ponctuelles App Store sans expiration, débitées après les minutes incluses. Sans renouvellement automatique.",
        ja: "有効期限なしの App Store 買い切り音声パック。無料・パス付属分から優先消費され、自動更新はありません。",
        ru: "Разовые пакеты минут App Store без срока действия. Расходуются после бонусных минут пропуска, без автопродления.",
        es: "Recargas únicas de App Store sin caducidad. Se usan tras los minutos incluidos y no se renuevan automáticamente.",
        ko: "유효기간이 없는 App Store 일회성 음성 충전 팩입니다. 기본 및 패스 제공 분을 먼저 사용하며 자동 갱신되지 않습니다.",
        de: "Einmalige App-Store-Aufladepakete ohne Ablaufdatum. Werden erst nach Freiminuten und Pass-Kontingent genutzt, keine automatische Verlängerung."
    )

    public static let audioGuideContextPrefix = LioCallLioText(
        en: "Audio Guide",
        zh: "导览插话中",
        fr: "Audioguide",
        ja: "音声ガイド連動",
        ru: "Аудиогид",
        es: "Audioguía",
        ko: "오디오 가이드 연동",
        de: "Audioguide"
    )

    public static let speakerUserLabel = LioCallLioText(
        en: "You",
        zh: "我",
        fr: "Vous",
        ja: "あなた",
        ru: "Вы",
        es: "Tú",
        ko: "나",
        de: "Du"
    )

    public static let signInRequiredToPurchaseVoicePack = LioCallLioText(
        en: "Sign in to your Go2China account before purchasing a Voice Pack so your minutes sync safely.",
        zh: "购买语音时长加购包前请先登录 Go2China 账号，确保验签入账绝不丢单。",
        fr: "Connectez-vous à votre compte Go2China avant d’acheter un pack vocal afin de synchroniser vos minutes.",
        ja: "音声パックを購入する前に Go2China アカウントへサインインし、通話時間を安全に同期してください。",
        ru: "Войдите в аккаунт Go2China перед покупкой пакета минут, чтобы безопасно зачислить баланс.",
        es: "Inicia sesión en tu cuenta de Go2China antes de comprar un paquete de voz para sincronizar tus minutos.",
        ko: "음성 팩을 구매하기 전에 Go2China 계정에 로그인하여 분 단위를 안전하게 동기화하세요.",
        de: "Melde dich bei deinem Go2China-Konto an, bevor du ein Sprachpaket kaufst, damit deine Minuten sicher gutgeschrieben werden."
    )

    /// All static `LioCallLioText` entries exposed for 100% 8-language & compliance unit testing.
    public static let allStaticCopyEntries: [LioCallLioText] = [
        callLioTitle,
        minimizeCapsuleLabel,
        sosPermanentlyFreeLabel,
        remainingMinutesAccessibility,
        trackQwenLabel,
        trackGeminiLabel,
        trackOfflineLabel,
        weakNetworkIndicator,
        billingPausedIndicator,
        halfRateStandbyIndicator,
        avatarListening,
        avatarThinking,
        avatarSpeaking,
        avatarAwaitingConfirmation,
        routeSpeaker,
        routeEarpiece,
        routeBluetooth,
        muteLabel,
        unmuteLabel,
        hangUpLabel,
        handsFreeModeLabel,
        holdToTalkModeLabel,
        holdToTalkPressPrompt,
        noisyStreetBanner,
        standby30sBanner,
        autoHangup60sNotice,
        balanceExhaustedNotice,
        privacyNoRawAudioBadge,
        swipeDownToStage1Hint,
        cardOfficialKnowledgeTag,
        cardTicketReleaseTag,
        cardShowCardTag,
        cardTripDraftTag,
        confirmTripDraftButton,
        discardTripDraftButton,
        tripDraftConfirmedBadge,
        tripDraftDiscardedBadge,
        speakMandarinButton,
        showLargeFullscreenButton,
        openOfficialLinkButton,
        capsuleExpandHint,
        summaryCardTitle,
        summaryConfirmedChangesHeading,
        summaryOfficialCardsHeading,
        summaryTranscriptToggle,
        summaryNoTranscript,
        topUpMinutesButton,
        voicePackSectionTitle,
        voicePackSectionSubtitle,
        audioGuideContextPrefix,
        speakerUserLabel,
        signInRequiredToPurchaseVoicePack,
    ]
}
