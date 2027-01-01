import Foundation

/// Build 113-E (`#2969`): 8-language catalog and UI copy for Beijing, Shanghai & Xi'an official-channel landmarks.
///
/// Every coordinate is verified GCJ-02 from `knowledge/places/{beijing,shanghai,xian}.v1.json`, and every
/// official ticket link is verified from `knowledge/attractions/booking-rules.v1.json` (`officialOnly = true`,
/// `partnerLinks = false`, `includesTicket = false`).
public enum LioAudioGuideData {
    // MARK: - Top-Level Entry & Compliance Copy (All 8 Languages)

    public static let screenTitle = LioAudioGuideCopy(
        en: "City Audio Guide",
        zh: "城市语音导览",
        fr: "Audioguide de ville",
        ja: "都市音声ガイド",
        ru: "Городской аудиогид",
        es: "Audioguía urbana",
        ko: "도시 음성 가이드",
        de: "Stadt-Audioguide"
    )

    /// User-visible Tools entry policy (EX-01 / Apple 2.5.4): GPS City Audio Guides is an always-available
    /// offline cultural guide in both Beta and App Store release builds, independent of Call Lio or StoreKit switches.
    public static func isToolsEntryVisible(info: [String: Any]? = Bundle.main.infoDictionary) -> Bool {
        _ = info
        return true
    }

    public static let screenSubtitle = LioAudioGuideCopy(
        en: "Offline 8-language GPS cultural commentary across 20 China cities",
        zh: "覆盖中国 20 大热门城市的 8 语离线 GPS 深度历史文化讲解",
        fr: "Commentaire culturel GPS hors ligne en 8 langues dans 20 villes de Chine",
        ja: "中国20都市を巡る8言語オフラインGPS歴史文化音声ガイド",
        ru: "Офлайн GPS-аудиогид на 8 языках по 20 городам Китая",
        es: "Audioguía cultural GPS sin conexión en 8 idiomas en 20 ciudades de China",
        ko: "중국 20개 주요 도시 8개 언어 오프라인 GPS 역사·문화 해설",
        de: "Offline-GPS-Kulturaudioguide in 8 Sprachen für 20 Städte in China"
    )

    public static let independentNoticeTitle = LioAudioGuideCopy(
        en: "Independent Audio Only · Zero Ticket Commissions",
        zh: "独立文化讲解 · 不含门票 · 零返佣",
        fr: "Audio indépendant · Sans billet · Zéro commission",
        ja: "独立音声ガイド・入場券別・手数料ゼロ",
        ru: "Только аудиогид · Без билетов · Без комиссий",
        es: "Solo audioguía · Sin entradas · Cero comisiones",
        ko: "독립 음성 해설 · 입장권 미포함 · 수수료 0%",
        de: "Nur Audioguide · Ohne Eintritt · Keine Provision"
    )

    public static let independentNoticeBody = LioAudioGuideCopy(
        en: "This guide offers independent cultural narration only — admission tickets are NOT included and zero third-party commission links are attached. Book entry directly through the official venue channel below.",
        zh: "本语音导览为独立历史文化讲解，不含入园门票且零第三方返佣链接，请直接通过下方官方渠道预约入馆。",
        fr: "Cet audioguide propose uniquement un commentaire culturel indépendant — les billets d'entrée ne sont PAS inclus et aucun lien affilié tiers n'est présent. Réservez directement via le canal officiel ci-dessous.",
        ja: "本音声ガイドは独立した歴史・文化解説のみであり、入場券は含まれず第三者手数料リンクも一切ありません。入館予約は下記の公式窓口から直接お手続きください。",
        ru: "Этот гид содержит только независимые культурные комментарии — входные билеты НЕ включены и сторонних партнёрских ссылок нет. Бронируйте посещение напрямую на официальном сайте ниже.",
        es: "Esta audioguía ofrece solo narración cultural independiente: las entradas NO están incluidas y no contiene enlaces con comisión de terceros. Reserva tu visita directamente en el canal oficial de abajo.",
        ko: "이 가이드는 독립 역사·문화 해설만 제공하며 입장권은 포함되지 않고 제3자 수수료 링크가 전혀 없습니다. 아래 공식 채널에서 직접 예약하세요.",
        de: "Dieser Guide bietet ausschließlich unabhängige Kulturkommentare — Eintrittskarten sind NICHT enthalten und es gibt keinerlei Provisionslinks Dritter. Buche deinen Eintritt direkt über den offiziellen Link unten."
    )

    public static let officialChannelActionLabel = LioAudioGuideCopy(
        en: "Official Venue Booking",
        zh: "前往官方购票渠道",
        fr: "Billetterie officielle",
        ja: "公式予約サイトを開く",
        ru: "Официальная касса",
        es: "Reserva oficial",
        ko: "공식 예매 채널 열기",
        de: "Offizielle Buchung"
    )

    public static let privacyBadgeTitle = LioAudioGuideCopy(
        en: "100% On-Device GPS · Zero Location Upload",
        zh: "100% 端侧 GPS 计算 · 位置绝不上传",
        fr: "GPS 100 % local · Aucune position envoyée",
        ja: "GPS判定は100%端末内・位置情報送信なし",
        ru: "100% локальный GPS · Без отправки геоданных",
        es: "GPS 100 % en el dispositivo · Sin subir ubicación",
        ko: "100% 기기 내 GPS 계산 · 위치 전송 없음",
        de: "100 % lokales GPS · Kein Standort-Upload"
    )

    public static let privacyBadgeDetail = LioAudioGuideCopy(
        en: "Geofence distance is computed locally in memory only. Your live location is never sent to any server or saved to logs.",
        zh: "电子围栏距离仅在手机内存中实时计算，您的位置绝不会上传服务器，也不会写入任何本地日志。",
        fr: "La distance des zones GPS est calculée uniquement en mémoire locale. Votre position n'est jamais envoyée ni enregistrée.",
        ja: "ジオフェンスの距離計算は端末メモリ内のみで完結し、現在地が送信・記録されることは一切ありません。",
        ru: "Расстояние до геозон вычисляется только в оперативной памяти устройства. Геопозиция не передаётся и не пишется в журналы.",
        es: "La distancia de geocerca se calcula solo en memoria local. Tu ubicación nunca se envía a servidores ni se guarda en registros.",
        ko: "지오펜스 거리는 기기 메모리에서만 계산되며, 실시간 위치는 절대 서버 전송이나 로그 저장이 되지 않습니다.",
        de: "Geofence-Abstände werden ausschließlich lokal im Arbeitsspeicher berechnet. Dein Standort wird nie übertragen oder gespeichert."
    )

    public static let previewBadgeLabel = LioAudioGuideCopy(
        en: "Free Preview",
        zh: "免费试听",
        fr: "Aperçu gratuit",
        ja: "無料試聴",
        ru: "Бесплатно",
        es: "Vista previa",
        ko: "무료 미리듣기",
        de: "Gratis-Vorschau"
    )

    public static let unlockedBadgeLabel = LioAudioGuideCopy(
        en: "Unlocked",
        zh: "已解锁",
        fr: "Débloqué",
        ja: "解放済み",
        ru: "Открыто",
        es: "Desbloqueado",
        ko: "잠금 해제됨",
        de: "Freigeschaltet"
    )

    public static let lockedBadgeLabel = LioAudioGuideCopy(
        en: "Full Guide",
        zh: "完整版章节",
        fr: "Guide complet",
        ja: "完全版",
        ru: "Полный гид",
        es: "Guía completa",
        ko: "전체 가이드",
        de: "Vollversion"
    )

    public static let previewGateNotice = LioAudioGuideCopy(
        en: "Chapter 1 is open for free offline listening at every landmark. Additional in-depth chapters unlock when full Audio Guide access is active.",
        zh: "每个地标第 1 章均开放免费离线试听；开启完整语音导览权限后可收听其余深度章节。",
        fr: "Le chapitre 1 est en écoute hors ligne gratuite pour chaque monument. Les chapitres avancés s'ouvrent avec l'accès Audioguide complet.",
        ja: "各地標の第1章は無料のオフライン試聴が可能です。追加の深掘り章は音声ガイド権限が有効になると再生できます。",
        ru: "Глава 1 каждого памятника открыта для бесплатного офлайн-прослушивания. Остальные главы открываются при активном доступе.",
        es: "El capítulo 1 está abierto gratis sin conexión en cada monumento. Los capítulos adicionales se activan con el acceso completo.",
        ko: "각 랜드마크의 1장은 무료 오프라인 미리듣기로 열려 있습니다. 추가 심화 챕터는 전체 가이드 권한 활성화 시 재생됩니다.",
        de: "Kapitel 1 ist an jedem Wahrzeichen kostenlos offline hörbar. Weitere Tiefenkapitel öffnen sich mit aktivem Audioguide-Zugang."
    )

    public static let geofenceToggleLabel = LioAudioGuideCopy(
        en: "Auto-play on GPS arrival",
        zh: "靠近地标 GPS 自动触发讲解",
        fr: "Lecture auto à l'arrivée GPS",
        ja: "GPS接近で解説を自動再生",
        ru: "Автозапуск по GPS у объекта",
        es: "Reproducción automática por GPS",
        ko: "GPS 도착 시 해설 자동 재생",
        de: "Auto-Start bei GPS-Ankunft"
    )

    public static let locationPermissionDeniedNotice = LioAudioGuideCopy(
        en: "Location access is turned off, so GPS auto-play is paused. You can still play all available chapters offline anytime.",
        zh: "未获得定位权限，已关闭靠近自动讲解；您仍可随时离线手动收听全部已开放章节。",
        fr: "L'accès à la position est désactivé : la lecture auto GPS est en pause. Vous pouvez toujours écouter les chapitres hors ligne.",
        ja: "位置情報の許可がオフのためGPS自動再生を停止しました。オフラインでの手動再生はいつでも利用できます。",
        ru: "Доступ к геолокации отключён, автозапуск по GPS приостановлен. Вы по-прежнему можете слушать главы офлайн вручную.",
        es: "El acceso a la ubicación está desactivado, por lo que la reproducción automática por GPS está en pausa. Aún puedes escuchar los capítulos sin conexión.",
        ko: "위치 권한이 꺼져 있어 GPS 자동 재생이 중지되었습니다. 오프라인 수동 재생은 언제든 이용할 수 있습니다.",
        de: "Der Standortzugriff ist deaktiviert, daher pausiert der GPS-Auto-Start. Du kannst alle offenen Kapitel weiterhin jederzeit offline abspielen."
    )

    public static let transcriptHeading = LioAudioGuideCopy(
        en: "Narration Script",
        zh: "讲解文稿",
        fr: "Texte du commentaire",
        ja: "解説スクリプト",
        ru: "Текст аудиогида",
        es: "Guion de la narración",
        ko: "해설 대본",
        de: "Sprechertext"
    )

    public static let askLioInterruptLabel = LioAudioGuideCopy(
        en: "Ask Lio",
        zh: "插话问 Lio",
        fr: "Demander à Lio",
        ja: "Lio に質問する",
        ru: "Спросить Lio",
        es: "Preguntar a Lio",
        ko: "Lio에게 질문하기",
        de: "Lio fragen"
    )

    public static let askLioInterruptSubtitle = LioAudioGuideCopy(
        en: "Pause guide · Ask about this stop · Auto-resume after",
        zh: "暂停预录导览 · 带当前景点插话问 Lio · 挂断自动续播",
        fr: "Mettre en pause · Question sur cette étape · Reprise auto",
        ja: "解説を一時停止・このスポットを質問・終了後自動再開",
        ru: "Пауза гида · Вопрос об этой точке · Автопродолжение",
        es: "Pausar guía · Preguntar por este punto · Reanudar al colgar",
        ko: "해설 일시정지 · 현재 지점 질문 · 통화 종료 후 자동 재개",
        de: "Guide pausieren · Zu diesem Ort fragen · Danach automatisch fortsetzen"
    )

    public static let askLioAutoResumedNotice = LioAudioGuideCopy(
        en: "Call ended — your city audio guide resumed automatically.",
        zh: "通话已结束，已为你自动续播当前景点导览。",
        fr: "Appel terminé — votre audioguide a repris automatiquement.",
        ja: "通話が終了し、音声ガイドを自動で再開しました。",
        ru: "Звонок завершён — аудиогид автоматически продолжил воспроизведение.",
        es: "Llamada finalizada: la audioguía se reanudó automáticamente.",
        ko: "통화가 종료되어 오디오 가이드가 자동으로 이어서 재생됩니다.",
        de: "Anruf beendet — dein Audioguide läuft automatisch weiter."
    )

    public static let chaptersHeading = LioAudioGuideCopy(
        en: "Chapters",
        zh: "导览章节",
        fr: "Chapitres",
        ja: "チャプター",
        ru: "Главы",
        es: "Capítulos",
        ko: "챕터 목록",
        de: "Kapitel"
    )

    public static let playLabel = LioAudioGuideCopy(
        en: "Play",
        zh: "播放",
        fr: "Lire",
        ja: "再生",
        ru: "Слушать",
        es: "Reproducir",
        ko: "재생",
        de: "Abspielen"
    )

    public static let pauseLabel = LioAudioGuideCopy(
        en: "Pause",
        zh: "暂停",
        fr: "Pause",
        ja: "一時停止",
        ru: "Пауза",
        es: "Pausar",
        ko: "일시정지",
        de: "Pause"
    )

    public static let stopLabel = LioAudioGuideCopy(
        en: "Stop",
        zh: "停止",
        fr: "Arrêter",
        ja: "停止",
        ru: "Стоп",
        es: "Detener",
        ko: "정지",
        de: "Stopp"
    )

    public static let previousChapterLabel = LioAudioGuideCopy(
        en: "Previous chapter",
        zh: "上一章",
        fr: "Chapitre précédent",
        ja: "前の章",
        ru: "Предыдущая глава",
        es: "Capítulo anterior",
        ko: "이전 챕터",
        de: "Vorheriges Kapitel"
    )

    public static let nextChapterLabel = LioAudioGuideCopy(
        en: "Next chapter",
        zh: "下一章",
        fr: "Chapitre suivant",
        ja: "次の章",
        ru: "Следующая глава",
        es: "Siguiente capítulo",
        ko: "다음 챕터",
        de: "Nächstes Kapitel"
    )

    public static let speedLabel = LioAudioGuideCopy(
        en: "Playback speed",
        zh: "播放倍速",
        fr: "Vitesse",
        ja: "再生速度",
        ru: "Скорость",
        es: "Velocidad",
        ko: "재생 속도",
        de: "Tempo"
    )

    public static let offlineVoiceTag = LioAudioGuideCopy(
        en: "Offline Voice Ready",
        zh: "离线语音就绪",
        fr: "Voix hors ligne prête",
        ja: "オフライン音声対応",
        ru: "Офлайн-озвучка готова",
        es: "Voz sin conexión lista",
        ko: "오프라인 음성 준비됨",
        de: "Offline-Stimme bereit"
    )

    public static let flagshipSectionLabel = LioAudioGuideCopy(
        en: "8-Lang Highlights",
        zh: "8 语精选地标",
        fr: "Incontournables 8 langues",
        ja: "8言語ハイライト",
        ru: "Главное · 8 языков",
        es: "Destacados 8 idiomas",
        ko: "8개 언어 핵심 명소",
        de: "8-Sprachen-Highlights"
    )

    public static let deepToursSectionLabel = LioAudioGuideCopy(
        en: "Deep City Routes",
        zh: "城市深度路线",
        fr: "Parcours approfondis",
        ja: "深掘り周遊ルート",
        ru: "Глубокие маршруты",
        es: "Rutas en profundidad",
        ko: "심화 도보·자전거 코스",
        de: "Tiefe Stadtrundgänge"
    )

    public static let bilingualScriptFallbackNotice = LioAudioGuideCopy(
        en: "Museum-grade bilingual narration (English & Chinese editions).",
        zh: "博物馆级中英双语深度讲解母稿，当前播报中文版。",
        fr: "Interface en français · Narration muséale approfondie lue en anglais.",
        ja: "日本語UI対応・博物館級の深掘り音声は英語で再生されます。",
        ru: "Интерфейс на русском · Подробный музейный аудиогид звучит на английском.",
        es: "Interfaz en español · La narración curatorial de museo se reproduce en inglés.",
        ko: "한국어 UI 지원 · 박물관급 심화 음성 해설은 영어로 재생됩니다.",
        de: "Oberfläche auf Deutsch · Der kuratierte Museums-Audiotext wird auf Englisch gesprochen."
    )

    public static let officialOnlyVenueBadge = LioAudioGuideCopy(
        en: "Official-Only · 0% Commission",
        zh: "官方独家预约 · 零返佣",
        fr: "Officiel uniquement · 0 % commission",
        ja: "公式窓口限定・手数料0%",
        ru: "Только официально · 0% комиссии",
        es: "Solo oficial · 0 % comisión",
        ko: "공식 채널 단독 · 수수료 0%",
        de: "Nur offiziell · 0 % Provision"
    )

    public static let manualTapToPlayLabel = LioAudioGuideCopy(
        en: "Indoor · Tap to play",
        zh: "室内展厅 · 点按收听",
        fr: "Intérieur · Toucher pour écouter",
        ja: "屋内展示・タップ再生",
        ru: "Внутри · Нажмите для старта",
        es: "Interior · Toca para escuchar",
        ko: "실내 전시 · 탭하여 재생",
        de: "Innenbereich · Zum Hören tippen"
    )

    public static let walkingCueHeading = LioAudioGuideCopy(
        en: "Walking Cue",
        zh: "步行指引",
        fr: "Repère de marche",
        ja: "歩き方メモ",
        ru: "Ориентир на маршруте",
        es: "Indicación de ruta",
        ko: "이동 안내",
        de: "Weghinweis"
    )

    public static let insiderStoryHeading = LioAudioGuideCopy(
        en: "Curator's Note",
        zh: "讲解彩蛋",
        fr: "Note du conservateur",
        ja: "学芸員メモ",
        ru: "Заметка куратора",
        es: "Nota del curador",
        ko: "큐레이터 노트",
        de: "Hinweis der Kuratoren"
    )

    public static let familyHookHeading = LioAudioGuideCopy(
        en: "Family & Kids",
        zh: "亲子互动",
        fr: "En famille",
        ja: "ファミリー向け",
        ru: "Для семьи и детей",
        es: "En familia",
        ko: "가족·어린이 포인트",
        de: "Für Familien"
    )

    public static let photoTipHeading = LioAudioGuideCopy(
        en: "Photo Spot",
        zh: "推荐机位",
        fr: "Angle photo",
        ja: "撮影スポット",
        ru: "Точка для фото",
        es: "Punto fotográfico",
        ko: "촬영 포인트",
        de: "Fotopunkt"
    )

    public static func geofenceStatusLabel(_ status: LioAudioGuideTriggerStatus) -> LioAudioGuideCopy {
        switch status {
        case .triggered:
            LioAudioGuideCopy(
                en: "Arrived · Playing stop guide",
                zh: "已进入围栏 · 正在播报",
                fr: "Arrivé · Lecture en cours",
                ja: "エリア到着・自動再生中",
                ru: "Вы на месте · Идёт рассказ",
                es: "Llegaste · Reproduciendo guía",
                ko: "도착 감지 · 해설 재생 중",
                de: "Angekommen · Wiedergabe aktiv"
            )
        case .insideDebounced:
            LioAudioGuideCopy(
                en: "Inside landmark zone",
                zh: "已在地标讲解区内",
                fr: "Dans la zone du monument",
                ja: "解説エリア内に滞在中",
                ru: "Внутри зоны памятника",
                es: "Dentro de la zona del monumento",
                ko: "랜드마크 해설 구역 안",
                de: "In der Wahrzeichen-Zone"
            )
        case .cooldownSuppressed:
            LioAudioGuideCopy(
                en: "Recently played · Tap to replay",
                zh: "刚播报过 · 点按可重听",
                fr: "Lu récemment · Touchez pour réécouter",
                ja: "再生済み・タップで再聴",
                ru: "Недавно прослушано · Нажмите для повтора",
                es: "Reproducido hace poco · Toca para repetir",
                ko: "최근 재생됨 · 탭하여 다시 듣기",
                de: "Kürzlich gehört · Zum Wiederholen tippen"
            )
        case .outside:
            LioAudioGuideCopy(
                en: "Listening locally for nearby landmarks",
                zh: "端侧监测附近官方地标围栏中",
                fr: "Détection locale des monuments proches",
                ja: "周辺の公式名所を端末内で待機中",
                ru: "Локальный поиск ближайших памятников",
                es: "Buscando monumentos cercanos en tu equipo",
                ko: "주변 공식 랜드마크 로컬 감지 중",
                de: "Lokale Erkennung naher Wahrzeichen aktiv"
            )
        case .lockedPreviewOnly:
            LioAudioGuideCopy(
                en: "Arrived at a full-guide chapter",
                zh: "已抵达完整版深度章节位置",
                fr: "Arrivé à un chapitre du guide complet",
                ja: "完全版チャプター地点に到着",
                ru: "Вы у главы полного аудиогида",
                es: "Llegaste a un capítulo de la guía completa",
                ko: "전체 가이드 챕터 위치에 도착",
                de: "Vollversions-Kapitel erreicht"
            )
        case .lowAccuracy:
            LioAudioGuideCopy(
                en: "Waiting for clearer GPS signal",
                zh: "等待更清晰的 GPS 定位信号",
                fr: "En attente d'un signal GPS plus précis",
                ja: "GPS信号の安定を待機中",
                ru: "Ожидание более точного сигнала GPS",
                es: "Esperando una señal GPS más precisa",
                ko: "더 정확한 GPS 신호 대기 중",
                de: "Warten auf genaueres GPS-Signal"
            )
        case .invalidCoordinate:
            LioAudioGuideCopy(
                en: "GPS fix unavailable",
                zh: "暂未获取到有效 GPS 定位",
                fr: "Signal GPS indisponible",
                ja: "有効なGPS位置を取得できません",
                ru: "Сигнал GPS недоступен",
                es: "Señal GPS no disponible",
                ko: "유효한 GPS 신호 없음",
                de: "Kein gültiges GPS-Signal"
            )
        }
    }

    public static func geofenceRadiusLabel(meters: Int, language: LioLanguage) -> String {
        language.pick(
            en: "GPS zone \(meters)m",
            zh: "GPS 围栏 \(meters) 米",
            fr: "Zone GPS \(meters) m",
            ja: "GPS範囲 \(meters)m",
            ru: "GPS-зона \(meters) м",
            es: "Zona GPS \(meters) m",
            ko: "GPS 반경 \(meters)m",
            de: "GPS-Zone \(meters) m"
        )
    }

    public static func chaptersCountLabel(_ count: Int, language: LioLanguage) -> String {
        switch language {
        case .english:
            return count == 1 ? "1 chapter" : "\(count) chapters"
        case .chinese:
            return "\(count) 章节"
        case .french:
            return count == 1 ? "1 chapitre" : "\(count) chapitres"
        case .japanese:
            return "\(count)章"
        case .russian:
            let mod100 = count % 100
            let mod10 = count % 10
            if mod100 >= 11 && mod100 <= 14 {
                return "\(count) глав"
            } else if mod10 == 1 {
                return "\(count) глава"
            } else if (2...4).contains(mod10) {
                return "\(count) главы"
            } else {
                return "\(count) глав"
            }
        case .spanish:
            return count == 1 ? "1 capítulo" : "\(count) capítulos"
        case .korean:
            return "\(count)개 챕터"
        case .german:
            return count == 1 ? "1 Kapitel" : "\(count) Kapitel"
        }
    }

    // MARK: - 3 Cities × 6 Flagship Official-Channel Landmarks (13 Chapters)

    public static let packs: [LioAudioGuidePack] = [
        // 1. Beijing — The Palace Museum (Forbidden City Central Axis)
        LioAudioGuidePack(
            id: "beijing.palace-museum",
            bookingRuleID: "beijing.palace-museum",
            placeID: "pl_bj_gugong",
            city: .beijing,
            title: LioAudioGuideCopy(
                en: "Forbidden City Central Axis Audio Walk",
                zh: "故宫中轴线深度语音导览",
                fr: "Parcours audio de l’axe central de la Cité interdite",
                ja: "故宮（紫禁城）中軸線ディープ音声ガイド",
                ru: "Аудиопрогулка по центральной оси Запретного города",
                es: "Audioguía del eje central de la Ciudad Prohibida",
                ko: "자금성(고궁) 중축선 심층 음성 가이드",
                de: "Audioguide: Zentralachse der Verbotenen Stadt"
            ),
            subtitle: LioAudioGuideCopy(
                en: "From Meridian Gate through the Three Great Halls to Jingshan Hill panorama",
                zh: "从午门穿行三大殿至景山俯瞰紫禁城金色殿顶",
                fr: "De la porte du Méridien aux trois grands palais jusqu’au panorama de Jingshan",
                ja: "午門から三大殿を抜け、景山公園から金色屋根の全景を望む",
                ru: "От Полуденных ворот через три главных зала к панораме холма Цзиншань",
                es: "Desde la Puerta del Meridiano y los Tres Grandes Salones hasta la vista de Jingshan",
                ko: "오문에서 삼대전을 지나 징산 공원 파노라마 전망까지",
                de: "Vom Mittagstor durch die Drei Großen Hallen bis zum Jingshan-Panorama"
            ),
            venueName: LioAudioGuideCopy(
                en: "The Palace Museum",
                zh: "故宫博物院",
                fr: "Cité interdite (Musée du Palais)",
                ja: "故宮博物院（紫禁城）",
                ru: "Запретный город (Музей Гугун)",
                es: "Ciudad Prohibida (Museo del Palacio)",
                ko: "자금성 (고궁박물원)",
                de: "Verbotene Stadt (Palastmuseum)"
            ),
            officialOnly: true,
            partnerLinks: false,
            includesTicket: false,
            officialTicketURL: URL(string: "https://ticket.dpm.org.cn/")!,
            officialChannelName: LioAudioGuideCopy(
                en: "Palace Museum Official Ticketing",
                zh: "故宫博物院官方购票",
                fr: "Billetterie officielle du Musée du Palais",
                ja: "故宮博物院 公式チケット窓口",
                ru: "Официальная касса Музея Гугун",
                es: "Taquilla oficial del Museo del Palacio",
                ko: "고궁박물원 공식 예매 채널",
                de: "Offizieller Ticketverkauf Palastmuseum"
            ),
            officialBookingNote: LioAudioGuideCopy(
                en: "Book 7 days ahead at 20:00 CST on ticket.dpm.org.cn with your passport. Closed Mondays except public holidays. Audio guide does not include admission.",
                zh: "提前 7 天 20:00 在故宫官方渠道凭护照实名预约，周一闭馆（法定节假日除外）。本语音导览不含门票。",
                fr: "Réservez 7 jours à l’avance à 20 h (CST) sur ticket.dpm.org.cn avec votre passeport. Fermé le lundi hors jours fériés. Billet non inclus.",
                ja: "7日前の20:00（中国時間）に公式サイトでパスポート実名予約が必要です。月曜休館（祝日除く）。入場券は別手配です。",
                ru: "Бронируйте за 7 дней в 20:00 (CST) на ticket.dpm.org.cn по паспорту. Выходной — понедельник (кроме праздников). Входной билет отдельно.",
                es: "Reserva 7 días antes a las 20:00 CST en ticket.dpm.org.cn con tu pasaporte. Cerrado los lunes salvo festivos. No incluye entrada.",
                ko: "방문 7일 전 20:00(중국시간) 공식 사이트에서 여권 실명 예약이 필요합니다. 월요일 휴관(공휴일 제외). 입장권 별도.",
                de: "7 Tage vorab um 20:00 CST auf ticket.dpm.org.cn mit Reisepass buchen. Montags außer an Feiertagen geschlossen. Eintritt nicht enthalten."
            ),
            stops: [
                LioAudioGuideStop(
                    id: "bj_gugong_01_axis_gate",
                    packID: "beijing.palace-museum",
                    placeID: "pl_bj_gugong",
                    order: 1,
                    isPreview: true,
                    geofenceEnabled: true,
                    anchor: LioAudioGuideCoordinate(latitude: 39.917839, longitude: 116.397029, system: .gcj02),
                    triggerRadiusMeters: 180,
                    exitHysteresisMeters: 60,
                    durationSeconds: 165,
                    title: LioAudioGuideCopy(
                        en: "Meridian Gate & Imperial Axis Geometry",
                        zh: "午门入阙与紫禁城中轴秩序",
                        fr: "Porte du Méridien et géométrie de l’axe impérial",
                        ja: "午門と紫禁城・中軸線の空間設計",
                        ru: "Полуденные ворота и геометрия императорской оси",
                        es: "Puerta del Meridiano y geometría del eje imperial",
                        ko: "오문 입구와 자금성 중축선 건축 질서",
                        de: "Mittagstor und Geometrie der Kaiserachse"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "How five curved marble bridges, crimson walls, and golden tiles stage imperial ritual.",
                        zh: "解码五座金水桥、红墙黄瓦与前朝礼制空间的层层递进。",
                        fr: "Cinq ponts de marbre, murs pourpres et tuiles vernissées dorées ouvrent la cour cérémonielle.",
                        ja: "五つの金水橋、朱色の壁、瑠璃瓦が演出する儀礼空間の序章。",
                        ru: "Пять мраморных мостов, алые стены и золотая черепица открывают парадный двор.",
                        es: "Cinco puentes de mármol, muros carmesí y tejas doradas marcan el inicio del ceremonial.",
                        ko: "다섯 금수교와 붉은 담장, 황금 유리기와가 여는 궁궐 의례의 서막.",
                        de: "Fünf Marmorbrücken, purpurrote Mauern und goldene Ziegel eröffnen den Zeremonialhof."
                    ),
                    script: LioAudioGuideCopy(
                        en: "Step past the towering U-shaped Meridian Gate and pause above the curved Inner Golden Water River. Completed in 1420 during the Yongle reign of the Ming dynasty, the Forbidden City aligns strictly along Beijing’s north-south central axis. Notice how yellow glazed roof tiles and vermilion columns reflect sunlight onto white marble terraces, separating public court ceremony here in the Outer Court from private family life further north.",
                        zh: "跨过巍峨的凹字形午门，缓步停驻在内金水桥畔。紫禁城建于明永乐年间、公元1420年落成，整座宫城严格沿着北京南北中轴线展开对称格局。抬头看明黄琉璃瓦、朱红殿柱与三层汉白玉须弥座交相辉映，脚下这座广阔广场正是前朝大典的序幕，与北侧肃静的内廷生活院落泾渭分明。",
                        fr: "Franchissez la monumentale porte du Méridien en forme de U et faites une pause près des cinq ponts de la rivière d’Eau d’Or intérieure. Achevée en 1420 sous l’empereur Yongle des Ming, la Cité interdite s’aligne rigoureusement sur l’axe nord-sud de Pékin. Observez les tuiles jaunes vernissées, les colonnes vermillon et les terrasses de marbre blanc qui distinguent ici la Cour extérieure cérémonielle des quartiers privés situés plus au nord.",
                        ja: "コの字型にそびえる午門をくぐり、弓なりに流れる内金水河の石橋で足を止めてみてください。明の永楽帝の時代に1420年に完成した紫禁城は、北京を南北に貫く中軸線に沿って厳格な左右対称で築かれています。黄色い瑠璃瓦と朱色の柱、白い大理石の基壇が織りなす壮麗な前朝広場は、奥に続く皇帝の私的空間である内廷とは明確に区切られています。",
                        ru: "Пройдите через величественные П-образные Полуденные ворота и остановитесь у пяти мраморных мостов Внутренней реки Золотой Воды. Завершённый в 1420 году при минском императоре Юнлэ, Запретный город строго выстроен вдоль главной оси Пекина с юга на север. Обратите внимание на золотистую глазурованную черепицу, алые колонны и беломраморные террасы: этот Внешний двор предназначался для государственных церемоний, в отличие от уединённого Внутреннего двора севернее.",
                        es: "Cruza la imponente Puerta del Meridiano en forma de U y detente junto a los cinco puentes curvos del Río del Agua Dorada Interior. Terminada en 1420 bajo el emperador Yongle de la dinastía Ming, la Ciudad Prohibida sigue con precisión el eje norte-sur de Pekín. Fíjate en las tejas amarillas vidriadas, las columnas bermellón y las terrazas de mármol blanco: aquí comienza la Corte Exterior ceremonial, separada de los patios privados del norte.",
                        ko: "웅장한 ㄷ자형 오문을 지나 완만하게 굽이치는 내금수교 위에서 잠시 걸음을 멈춰 보세요. 명나라 영락제 시기인 1420년에 완공된 자금성은 베이징의 남북 중축선을 따라 엄격한 좌우 대칭으로 배치되었습니다. 황금빛 유리기와와 붉은 기둥, 하얀 대리석 기단이 어우러진 이곳 외조 광장은 북쪽 내정의 사적인 생활 공간과 뚜렷이 구분되는 국가 의례의 무대였습니다.",
                        de: "Durchschreite das mächtige U-förmige Mittagstor und halte kurz an den fünf geschwungenen Marmorbrücken über den Inneren Goldwasserfluss inne. Die 1420 unter Ming-Kaiser Yongle vollendete Verbotene Stadt folgt exakt der Nord-Süd-Zentralachse Pekings. Gelb glasierte Dachziegel, zinnoberrote Säulen und weiße Marmorterrassen inszenieren hier den zeremoniellen Äußeren Hof, klar getrennt von den privaten Gemächern weiter nördlich."
                    )
                ),
                LioAudioGuideStop(
                    id: "bj_gugong_02_three_halls",
                    packID: "beijing.palace-museum",
                    placeID: "pl_bj_gugong",
                    order: 2,
                    isPreview: false,
                    geofenceEnabled: false,
                    anchor: LioAudioGuideCoordinate(latitude: 39.917839, longitude: 116.397029, system: .gcj02),
                    triggerRadiusMeters: 180,
                    exitHysteresisMeters: 60,
                    durationSeconds: 195,
                    title: LioAudioGuideCopy(
                        en: "The Three Great Halls & Roof-Ridge Symbols",
                        zh: "太和三大殿与檐角瑞兽礼制",
                        fr: "Les Trois Grands Palais et les figures faîtières",
                        ja: "太和殿など三大殿と屋根の瑞獣彫刻",
                        ru: "Три великих зала и символика фигурок на крышах",
                        es: "Los Tres Grandes Salones y las figuras del tejado",
                        ko: "태화전 삼대전과 지붕 잡상의 상징",
                        de: "Die Drei Großen Hallen und Dachreiter-Symbole"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "Read the Hall of Supreme Harmony’s ten roof beasts, cloud-dragon slab, and ceremonial acoustics.",
                        zh: "细看太和殿十只屋脊走兽、丹陛云龙石雕与明清大朝礼仪格局。",
                        fr: "Décryptez les dix créatures faîtières du palais de l’Harmonie suprême et la rampe de marbre aux dragons.",
                        ja: "太和殿だけの十体の屋根飾りと、皇帝の儀礼を支えた大理石の龍彫刻を読み解きます。",
                        ru: "Разберите значение десяти фигурок на коньке Зала Высшей Гармонии и мраморного рельефа с драконами.",
                        es: "Descubre las diez figuras del tejado del Salón de la Armonía Suprema y la rampa de dragones de mármol.",
                        ko: "태화전 지붕의 열 마리 잡상과 대리석 운룡 조각에 담긴 황실 의례를 살펴봅니다.",
                        de: "Entdecke die zehn Dachfiguren der Halle der Höchsten Harmonie und die kaiserliche Drachenrampe."
                    ),
                    script: LioAudioGuideCopy(
                        en: "Rising on a triple-tiered marble platform shaped like the Chinese character for soil, the Hall of Supreme Harmony is the grandest surviving timber hall in China. Look up at the corner eaves: you can count ten miniature glazed beasts trailing an immortal riding a phoenix—an unmatched rank reserved solely for this hall. Behind it, the compact Hall of Central Harmony offered the emperor a quiet preparation pause, while the Hall of Preserving Harmony hosted the highest-level imperial civil examinations.",
                        zh: "巍然矗立于三层“土”字形汉白玉台基上的太和殿，是中国现存规模最宏大的木构宫殿。举目望向垂脊檐角，仙人骑凤之后整整排列着十只琉璃走兽，这是中国古建中独一无二的最高等级规制。太和殿之后的方亭式中和殿供皇帝大典前小憩演礼，而北侧保和殿在清代乾隆以后更是举行全国最高级别殿试的考场。",
                        fr: "Érigé sur une triple terrasse de marbre, le palais de l’Harmonie suprême est le plus vaste édifice en bois conservé en Chine. Levez les yeux vers les arêtes du toit : dix figurines vernissées suivent un immortel chevauchant un phénix, un rang unique réservé à ce seul pavillon. Juste derrière, le pavillon de l’Harmonie centrale offrait une halte avant les audiences, tandis que celui de la Préservation de l’Harmonie accueillait les examens impériaux du palais.",
                        ja: "三層の白大理石基壇にそびえる太和殿は、中国に現存する最大級の木造宮殿です。屋根の四隅を見上げると、鳳凰に乗る仙人の後ろに十体の瑞獣が並んでおり、この数は太和殿だけに許された最高格式を示しています。奥の中和殿は皇帝が儀式の前に休息した場所であり、さらに北の保和殿では科挙の最終試験である殿試が執り行われました。",
                        ru: "Возвышающийся на трёхъярусной мраморной террасе Зал Высшей Гармонии — крупнейшее сохранившееся деревянное дворцовое здание Китая. Взгляните на углы крыши: вслед за бессмертным на фениксе выстроились десять глазурованных фигурок — высший статус, принадлежавший лишь этому залу. За ним Зал Полной Гармонии служил для передышки императора перед церемонией, а в Зале Сохранения Гармонии проводился финальный дворцовый экзамен кэцзюй.",
                        es: "Alzado sobre una triple terraza de mármol blanco, el Salón de la Armonía Suprema es el mayor pabellón imperial de madera conservado en China. Mira las esquinas del tejado: tras un inmortal sobre un fénix se alinean diez figuras vidriadas, una jerarquía única reservada solo a este edificio. Detrás, el Salón de la Armonía Central servía de antesala imperial y el Salón de la Preservación de la Armonía acogía los exámenes imperiales superiores.",
                        ko: "삼단 백대리석 기단 위에 우뚝 선 태화전은 중국에 현존하는 가장 웅장한 목조 궁전입니다. 지붕 추녀 끝을 올려다보면 봉황을 탄 신선 뒤로 열 마리의 유리기와 잡상이 줄지어 있는데, 이는 오직 태화전만 지닌 최고 품격의 상징입니다. 뒤편 중화전은 황제가 의식 직전 숨을 고르던 공간이었고, 보화전에서는 청대 최고 단계 과거 시험인 전시가 치러졌습니다.",
                        de: "Auf einer dreistufigen Marmorterrasse erhebt sich die Halle der Höchsten Harmonie als größte erhaltene Holzhalle Chinas. An den Dachgraten folgen einem Unsterblichen auf einem Phönix genau zehn glasierte Fabelwesen — ein Rang, der ausschließlich dieser Halle zustand. Dahinter diente die Halle der Mittleren Harmonie als kaiserlicher Ruheraum, während in der Halle der Wahrung der Harmonie die höchsten Beamtenprüfungen stattfanden."
                    )
                ),
                LioAudioGuideStop(
                    id: "bj_gugong_03_jingshan_axis",
                    packID: "beijing.palace-museum",
                    placeID: "pl_bj_jingshan",
                    order: 3,
                    isPreview: false,
                    geofenceEnabled: true,
                    anchor: LioAudioGuideCoordinate(latitude: 39.925875, longitude: 116.396551, system: .gcj02),
                    triggerRadiusMeters: 180,
                    exitHysteresisMeters: 60,
                    durationSeconds: 150,
                    title: LioAudioGuideCopy(
                        en: "Jingshan Hill Panorama Over the Golden Roofs",
                        zh: "出神武门登景山：紫禁城全景收官",
                        fr: "Panorama de la colline Jingshan sur les toits d’or",
                        ja: "景山公園から見渡す紫禁城の黄金パノラマ",
                        ru: "Панорама золотых крыш с холма Цзиншань",
                        es: "Panorámica de los tejados dorados desde Jingshan",
                        ko: "징산 공원 정상에서 내려다보는 자금성 파노라마",
                        de: "Jingshan-Hügel: Panoramablick über die goldenen Dächer"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "Why earth dug from the palace moat became Beijing’s classic central-axis viewpoint.",
                        zh: "护城河泥土堆筑的煤山如何成为读懂北京中轴对称格局的绝佳制高点。",
                        fr: "Comment la terre des douves du palais forma le meilleur belvédère sur l’axe central.",
                        ja: "堀の土を積み上げて築かれた景山が、なぜ中軸線を見渡す特等席なのかを解説します。",
                        ru: "Как искусственный холм из земли дворцового рва стал лучшей смотровой точкой оси.",
                        es: "Cómo la tierra excavada del foso imperial creó el mirador clásico del eje central.",
                        ko: "궁궐 해자 흙으로 쌓은 징산이 베이징 중축선 최고의 전망대가 된 이야기.",
                        de: "Wie der Aushub des Palastgrabens zum klassischen Aussichtspunkt der Zentralachse wurde."
                    ),
                    script: LioAudioGuideCopy(
                        en: "Right across the moat from the Forbidden City’s north exit stands Jingshan Hill, sculpted from earth excavated when digging the palace moat and lakes. In traditional Chinese siting principles, a protective hill to the north shields the palace from winter winds while anchoring the urban skyline. From the Pavilion of Everlasting Spring at the summit, look due south to see the unbroken golden river of palace roofs marching straight down Beijing’s central axis.",
                        zh: "走出故宫北侧神武门，隔街相望的景山便是由当年开凿护城河与南海的泥土堆筑而成。在中国传统营城理念中，宫城北侧背山面水既可屏障冬日寒风，又为中轴天际线定下视觉锚点。登上山顶万春亭向正南远眺，层叠起伏的金色宫殿屋脊笔直绵延，整条北京中轴线的恢宏秩序尽收眼底。",
                        fr: "Juste en face de la sortie nord de la Cité interdite s’élève la colline Jingshan, façonnée avec la terre extraite lors du creusement des douves. Selon les principes classiques d’urbanisme chinois, une colline au nord protège le palais des vents d’hiver et ancre la perspective impériale. Depuis le pavillon du Printemps éternel au sommet, regardez plein sud : les toits dorés défilent en ligne droite le long de l’axe central de Pékin.",
                        ja: "故宮北側の神武門を出て通りを渡ると、堀を掘った土を積み上げて築かれた景山が目の前に現れます。中国の伝統的な都城設計では、北に山を背負うことで冬の寒風を防ぎ、都市全体の重心を整えるとされました。山頂の万春亭から真南を見下ろせば、黄金色の瓦屋根が一直線に連なる北京中軸線の美しさを一望できます。",
                        ru: "Прямо через ров от северного выхода из Запретного города возвышается холм Цзиншань, насыпанный из грунта, вынутого при строительстве дворцовых рвов. По классическим правилам градостроительства холм на севере защищал дворец от зимних ветров и задавал силуэт столицы. С вершины у Павильона Вечной Весны откроется прямой вид на юг — на бесконечную золотую линию дворцовых крыш вдоль центральной оси Пекина.",
                        es: "Frente a la salida norte de la Ciudad Prohibida se eleva la colina Jingshan, moldeada con la tierra excavada al abrir el foso y los lagos del palacio. Según el diseño urbano tradicional chino, una colina al norte resguarda el palacio de los vientos invernales y equilibra el horizonte. Desde el Pabellón de la Primavera Eterna en la cima, mira hacia el sur para contemplar la línea dorada de tejados sobre el eje central de Pekín.",
                        ko: "자금성 북쪽 신무문을 나와 해자를 건너면 궁궐 해자를 파낸 흙으로 쌓아 올린 징산이 마주하고 있습니다. 중국 전통 도성 배치에서 북쪽의 언덕은 겨울 찬바람을 막아 주고 도시 스카이라인의 중심을 잡아 주는 역할을 했습니다. 정상 만춘정에서 정남쪽을 바라보면 황금빛 궁궐 지붕들이 베이징 중축선을 따라 일직선으로 펼쳐지는 장관을 한눈에 담을 수 있습니다.",
                        de: "Direkt gegenüber dem Nordausgang der Verbotenen Stadt erhebt sich der Jingshan-Hügel, aufgeschüttet aus dem Aushub des Palastgrabens. Nach klassischer chinesischer Stadtplanung schützt ein Hügel im Norden den Palast vor Winterwinden und verankert die Skyline. Vom Pavillon des Ewigen Frühlings auf dem Gipfel blickst du genau nach Süden auf das goldene Dächermeer entlang der Pekinger Zentralachse."
                    )
                ),
            ]
        ),

        // 2. Beijing — National Museum of China
        LioAudioGuidePack(
            id: "beijing.national-museum",
            bookingRuleID: "beijing.national-museum",
            placeID: "pl_bj_guojia_bowuguan",
            city: .beijing,
            title: LioAudioGuideCopy(
                en: "National Museum of China Highlights Audio Guide",
                zh: "中国国家博物馆「古代中国」语音精讲",
                fr: "Audioguide des chefs-d’œuvre du Musée national de Chine",
                ja: "中国国家博物館「古代中国」ハイライト音声ガイド",
                ru: "Аудиогид по залам Национального музея Китая",
                es: "Audioguía destacada del Museo Nacional de China",
                ko: "중국 국가박물관 고대중국 핵심 음성 가이드",
                de: "Audioguide: Höhepunkte im Chinesischen Nationalmuseum"
            ),
            subtitle: LioAudioGuideCopy(
                en: "Navigate 5,000 years of bronzes, jade, Silk Road relics, and imperial porcelain",
                zh: "高效串联青铜礼器、玉雕纹饰、丝路文物与历代瓷艺精华",
                fr: "Cinq millénaires de bronzes rituels, jades, trésors de la Route de la soie et porcelaines",
                ja: "青銅礼器・玉器・シルクロード文物・歴代陶磁器を時代順にたどる",
                ru: "Пять тысячелетий бронзы, нефрита, находок Шёлкового пути и фарфора",
                es: "Recorre cinco milenios de bronces rituales, jade, Ruta de la Seda y porcelana",
                ko: "청동 예기, 옥기, 실크로드 유물, 역대 도자기를 시대순으로 감상",
                de: "Fünf Jahrtausende Ritualbronzen, Jade, Seidenstraßenfunde und Porzellan"
            ),
            venueName: LioAudioGuideCopy(
                en: "National Museum of China",
                zh: "中国国家博物馆",
                fr: "Musée national de Chine",
                ja: "中国国家博物館",
                ru: "Национальный музей Китая",
                es: "Museo Nacional de China",
                ko: "중국 국가박물관",
                de: "Chinesisches Nationalmuseum"
            ),
            officialOnly: true,
            partnerLinks: false,
            includesTicket: false,
            officialTicketURL: URL(string: "https://www.chnmuseum.cn/")!,
            officialChannelName: LioAudioGuideCopy(
                en: "National Museum of China Official Site",
                zh: "中国国家博物馆官网",
                fr: "Site officiel du Musée national de Chine",
                ja: "中国国家博物館 公式サイト",
                ru: "Официальный сайт Национального музея Китая",
                es: "Sitio oficial del Museo Nacional de China",
                ko: "중국 국가박물관 공식 사이트",
                de: "Offizielle Website Chinesisches Nationalmuseum"
            ),
            officialBookingNote: LioAudioGuideCopy(
                en: "Free real-name reservation opens 7 days ahead at 17:00 CST on chnmuseum.cn (passport accepted). Closed Mondays except public holidays. Audio guide is separate.",
                zh: "免费实名预约，提前 7 天每日 17:00 在官网放票，支持护照，周一闭馆（法定节假日除外）。语音导览与入馆预约完全独立。",
                fr: "Réservation nominative gratuite 7 jours avant à 17 h (CST) sur chnmuseum.cn (passeport accepté). Fermé le lundi hors jours fériés.",
                ja: "無料実名予約は7日前の17:00（中国時間）に公式サイトで開始（パスポート対応）。月曜休館（祝日除く）。",
                ru: "Бесплатная именная бронь открывается за 7 дней в 17:00 (CST) на chnmuseum.cn по паспорту. Понедельник — выходной.",
                es: "Reserva nominal gratuita 7 días antes a las 17:00 CST en chnmuseum.cn con pasaporte. Cerrado los lunes salvo festivos.",
                ko: "무료 실명 예약은 7일 전 17:00(중국시간) 공식 사이트에서 여권으로 신청합니다. 월요일 휴관(공휴일 제외).",
                de: "Kostenlose namentliche Reservierung 7 Tage vorab um 17:00 CST auf chnmuseum.cn (Reisepass akzeptiert). Montags geschlossen."
            ),
            stops: [
                LioAudioGuideStop(
                    id: "bj_nmc_01_ancient_bronze",
                    packID: "beijing.national-museum",
                    placeID: "pl_bj_guojia_bowuguan",
                    order: 1,
                    isPreview: true,
                    geofenceEnabled: true,
                    anchor: LioAudioGuideCoordinate(latitude: 39.905374, longitude: 116.401304, system: .gcj02),
                    triggerRadiusMeters: 160,
                    exitHysteresisMeters: 60,
                    durationSeconds: 175,
                    title: LioAudioGuideCopy(
                        en: "Ancient China Gallery: Bronze & Jade Foundations",
                        zh: "古代中国序厅：玉礼与商周青铜重器",
                        fr: "Galerie Chine ancienne : fondations de bronze et de jade",
                        ja: "古代中国展示室：玉器と商周青銅礼器の誕生",
                        ru: "Галерея Древнего Китая: нефрит и ритуальная бронза",
                        es: "Galería China Antigua: fundamentos de jade y bronce",
                        ko: "고대중국 전시실: 옥기와 상·주 청동 예기",
                        de: "Galerie Altes China: Bronze- und Jade-Fundamente"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "How piece-mold bronze vessels like Houmuwu Ding encoded lineage, ritual, and state authority.",
                        zh: "从后母戊鼎与四羊方尊看商周范铸工艺如何承载礼制与铭文记忆。",
                        fr: "Comment les bronzes moulés comme le tripode Houmuwu incarnaient rites et pouvoir royal.",
                        ja: "后母戊鼎や四羊方尊など、古代青銅器に刻まれた礼制と鋳造技術を読み解きます。",
                        ru: "Как ритуальные бронзовые сосуды вроде треножника Хоумуу передавали власть и летопись.",
                        es: "Cómo los bronces ceremoniales como el caldero Houmuwu expresaban linaje y autoridad estatal.",
                        ko: "후모무정 등 상·주 청동 예기가 어떻게 의례와 왕권을 담았는지 살펴봅니다.",
                        de: "Wie Ritualbronzen wie der Houmuwu-Dreifuß Ahnenkult, Schrift und Herrschaft verbanden."
                    ),
                    script: LioAudioGuideCopy(
                        en: "Head straight down to the underground Ancient China exhibition, which arranges artifacts strictly along a chronological arc. In the Shang and Zhou halls, stand beside the colossal Houmuwu rectangular bronze ding—cast over 3,000 years ago using multi-section clay molds. Rather than everyday cookware, heavy ritual bronzes and inscribed tripods functioned as enduring legal and ancestral documents of early Chinese states.",
                        zh: "走进地下一层“古代中国”基本陈列，展线依照历史纪年清晰铺展，最适合海外访客系统读懂中华文明脉络。在商周展区驻足于重达八百余公斤的后母戊鼎前：三千多年前工匠采用多块陶范分铸合铸，才成就这件雄浑巨器。这些厚重青铜礼器并非日常炊具，其上铸刻的铭文正是早期王朝记录宗族血脉、册命与盟约的立体史书。",
                        fr: "Descendez directement vers l’exposition permanente Chine ancienne, organisée selon une chronologie limpide. Dans les salles Shang et Zhou, arrêtez-vous devant le monumental tripode en bronze Houmuwu, fondu il y a plus de trois mille ans grâce à des moules en argile assemblés. Loin d’être des ustensiles ordinaires, ces bronzes lourds et leurs inscriptions gravées faisaient office d’archives rituelles et politiques des premiers États chinois.",
                        ja: "地下1階の常設展「古代中国」は時代順に構成されており、中国史の大きな流れを掴むのに最適です。商・周の展示室では、3000年以上前に複数の土型を組み合わせて鋳造された巨大な青銅器「后母戊鼎」に注目してください。重厚な青銅礼器は日常の鍋ではなく、内側に刻まれた銘文とともに王朝の正統性と祭祀を伝える歴史資料でした。",
                        ru: "Спуститесь прямо в постоянную экспозицию «Древний Китай», выстроенную в строгом хронологическом порядке. В залах эпох Шан и Чжоу остановитесь у массивного бронзового треножника Хоумуу, отлитого более трёх тысяч лет назад в составных глиняных формах. Тяжёлые ритуальные сосуды служили не бытовой утварью, а монументальными летописями власти, обрядов и родовой памяти.",
                        es: "Baja directamente a la exposición permanente China Antigua, ordenada en un recorrido cronológico muy claro. En las salas Shang y Zhou, contempla el colosal caldero de bronce Houmuwu, fundido hace más de tres mil años mediante moldes de arcilla por secciones. Más que utensilios cotidianos, estos bronces rituales y sus inscripciones actuaban como documentos perdurables de linaje y autoridad.",
                        ko: "지하 1층 상설전 ‘고대중국’은 시대순으로 명쾌하게 배치되어 중국 역사의 흐름을 한눈에 익히기 좋습니다. 상·주 시대 전시실에서는 3천 년 전 분할 토범 주조 기술로 완성된 거대한 청동 솥 후모무정 앞에 서 보세요. 묵직한 청동 예기와 내부 명문은 일상 조리 도구가 아니라 초기 왕조의 권위와 제례 기록을 남긴 역사서였습니다.",
                        de: "Geh direkt hinunter in die Dauerausstellung Altes China, die streng chronologisch durch die Dynastien führt. In den Shang- und Zhou-Sälen steht der gewaltige Bronze-Dreifuß Houmuwu, vor über 3.000 Jahren in mehrteiligen Tonformen gegossen. Diese schweren Ritualgefäße und ihre Inschriften waren kein Kochgeschirr, sondern dauerhafte Staats- und Ahnenurkunden früher Reiche."
                    )
                ),
                LioAudioGuideStop(
                    id: "bj_nmc_02_silk_porcelain",
                    packID: "beijing.national-museum",
                    placeID: "pl_bj_guojia_bowuguan",
                    order: 2,
                    isPreview: false,
                    geofenceEnabled: false,
                    anchor: LioAudioGuideCoordinate(latitude: 39.905374, longitude: 116.401304, system: .gcj02),
                    triggerRadiusMeters: 160,
                    exitHysteresisMeters: 60,
                    durationSeconds: 180,
                    title: LioAudioGuideCopy(
                        en: "Silk Road Cosmopolitanism & Dynastic Porcelain",
                        zh: "汉唐丝路交流与宋明官窑瓷艺",
                        fr: "Cosmopolitisme de la Route de la soie et porcelaines impériales",
                        ja: "漢唐シルクロードの国際交流と宋明の陶磁芸術",
                        ru: "Космополитизм Шёлкового пути и династический фарфор",
                        es: "Cosmopolitismo de la Ruta de la Seda y porcelana dinástica",
                        ko: "한·당 실크로드 교류와 송·명 황실 도자기",
                        de: "Seidenstraßen-Kosmopolitismus und kaiserliches Porzellan"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "Spot Central Asian motifs on Tang tri-color camels and cobalt blue pigment from Persia on Ming vases.",
                        zh: "在唐三彩驼队与青花瓷器间看见欧亚商道与美学交融。",
                        fr: "Repérez les musiciens d’Asie centrale sur les chameaux Tang et le bleu de cobalt sur la porcelaine Ming.",
                        ja: "唐三彩のラクダ楽団や青花磁器のコバルト顔料に息づくユーラシア交流を見つめます。",
                        ru: "Рассмотрите среднеазиатских музыкантов на верблюдах Тан и кобальтовую роспись фарфора Мин.",
                        es: "Observa músicos de Asia Central en camellos Tang y el azul cobalto en las porcelanas Ming.",
                        ko: "당삼채 낙타 악단과 명대 청화백자에 스며든 동서 문명 교류를 읽어 봅니다.",
                        de: "Entdecke zentralasiatische Musiker auf Tang-Kamelen und Kobaltblau auf Ming-Porzellan."
                    ),
                    script: LioAudioGuideCopy(
                        en: "As you move from the Han into the Tang and Song galleries, watch how objects open outward toward Eurasia. Glazed Tang tri-color camels carry Central Asian musicians and silk bundles, capturing an era when overland caravans linked Chang’an with Samarkand and Baghdad. By the Ming and Qing halls, delicate blue-and-white porcelain blends fine Jingdezhen kaolin clay with imported cobalt pigment, turning Chinese ceramics into a global visual language.",
                        zh: "顺着展厅从两汉步入盛唐与宋元明清，你会清晰看见器物气质向欧亚大陆敞开。釉色明丽的唐三彩载乐骆驼定格了西域乐师与丝绸商队的身影，映照出长安通往中亚与西亚的繁盛交流。行至明清展区，景德镇高岭土坯体遇上远道而来的钴料绘就青花瓷，令中国陶瓷成为跨越海洋的世界美学语言。",
                        fr: "En passant des salles Han aux galeries Tang et Song, observez l’ouverture vers l’Eurasie. Les chameaux Tang en céramique sancai portent des musiciens d’Asie centrale et des ballots de soie, témoignant des caravanes reliant Chang’an à Samarcande. Plus loin, les porcelaines bleu et blanc Ming marient le kaolin de Jingdezhen au cobalt importé, forgeant un langage esthétique mondial.",
                        ja: "漢から唐・宋の展示室へ進むと、器物にユーラシア世界との活発な交流が色濃く表れます。鮮やかな唐三彩のラクダに乗る楽隊像は、長安と中央アジアを結んだ隊商の賑わいを生き生きと伝えます。明・清のコーナーでは、景徳鎮の白磁と西方由来のコバルト顔料が融合した青花磁器が、世界へ広がった美意識を物語ります。",
                        ru: "Переходя из залов Хань к эпохам Тан и Сун, вы увидите, как искусство раскрывается навстречу всей Евразии. Глазурованные верблюды саньцай эпохи Тан везут музыкантов из Центральной Азии и тюки шёлка — живой отпечаток караванной эпохи. А в залах Мин и Цин бело-синий фарфор соединяет каолин Цзиндэчжэня с привозным кобальтом, став общим языком искусства по всему миру.",
                        es: "Al avanzar de las salas Han a las galerías Tang y Song, observa cómo las piezas se abren hacia Eurasia. Los camellos Tang vidriados en tres colores llevan músicos de Asia Central y fardos de seda, reflejando el auge de las caravanas hacia Samarcanda. En las salas Ming y Qing, la porcelana azul y blanca une el caolín de Jingdezhen con pigmento cobalto importado en un lenguaje estético universal.",
                        ko: "한나라에서 당·송 전시실로 이동하면 유물 속에 유라시아 대륙과의 활발한 교류가 선명하게 드러납니다. 화려한 당삼채 낙타 위 서역 악사들은 장안과 중앙아시아를 잇던 대상들의 활기를 생생히 전합니다. 명·청 전시실의 청화백자는 징더전의 고령토와 서역에서 전해진 코발트 안료가 만나 세계인의 미적 언어로 자리 잡았습니다.",
                        de: "Beim Übergang von den Han- in die Tang- und Song-Säle öffnet sich die Formenwelt sichtbar nach Eurasien. Dreifarbig glasierte Tang-Kamele tragen zentralasiatische Musiker und Seidenballen — ein lebendiges Echo der Karawanen nach Samarkand. In den Ming- und Qing-Sälen verbindet Blau-Weiß-Porzellan feines Kaolin aus Jingdezhen mit importiertem Kobalt zu einer weltweiten Kunstsprache."
                    )
                ),
            ]
        ),

        // 3. Beijing — Summer Palace & Long Corridor
        LioAudioGuidePack(
            id: "beijing.summer-palace",
            bookingRuleID: "beijing.summer-palace",
            placeID: "pl_bj_yiheyuan",
            city: .beijing,
            title: LioAudioGuideCopy(
                en: "Summer Palace & Long Corridor Garden Walk",
                zh: "颐和园山水与长廊彩画语音导览",
                fr: "Balade audio du Palais d’Été et du Long Corridor",
                ja: "頤和園・昆明湖と長廊の庭園音声ガイド",
                ru: "Аудиопрогулка по Летнему дворцу и Длинному коридору",
                es: "Audioguía del Palacio de Verano y el Gran Corredor",
                ko: "이화원 쿤밍호와 장랑 정원 음성 가이드",
                de: "Audioguide: Sommerpalast und Langer Wandelgang"
            ),
            subtitle: LioAudioGuideCopy(
                en: "Borrowed mountain scenery, Kunming Lake hydraulics, and 728 meters of painted beams",
                zh: "赏借景西山、昆明湖水利布局与七百余米苏式彩画长廊",
                fr: "Paysage emprunté des collines de l’Ouest, lac Kunming et 728 mètres de poutres peintes",
                ja: "西山の借景、昆明湖の造園構造、全長728mの彩画長廊を歩く",
                ru: "Заимствованный пейзаж Западных гор, озеро Куньмин и 728 метров расписных балок",
                es: "Paisaje prestado de las Colinas del Oeste, lago Kunming y 728 metros de vigas pintadas",
                ko: "서산 차경 미학, 쿤밍호 수경 배치, 728m 채화 장랑 산책",
                de: "Geliehene Bergkulisse, Kunming-See und 728 Meter bemalte Holzbalken"
            ),
            venueName: LioAudioGuideCopy(
                en: "Summer Palace",
                zh: "颐和园",
                fr: "Palais d’Été",
                ja: "頤和園",
                ru: "Летний дворец Ихэюань",
                es: "Palacio de Verano",
                ko: "이화원",
                de: "Sommerpalast"
            ),
            officialOnly: true,
            partnerLinks: false,
            includesTicket: false,
            officialTicketURL: URL(string: "https://www.bjgyol.com.cn/")!,
            officialChannelName: LioAudioGuideCopy(
                en: "Beijing Municipal Parks Official Platform (bjgyol.com.cn)",
                zh: "北京公园官方平台「畅游公园」",
                fr: "Plateforme officielle des parcs de Pékin (bjgyol.com.cn)",
                ja: "北京市公園公式予約「暢遊公園」(bjgyol.com.cn)",
                ru: "Официальная платформа парков Пекина (bjgyol.com.cn)",
                es: "Plataforma oficial de parques de Pekín (bjgyol.com.cn)",
                ko: "베이징 시립공원 공식 예매 (bjgyol.com.cn)",
                de: "Offizielle Plattform Pekinger Parks (bjgyol.com.cn)"
            ),
            officialBookingNote: LioAudioGuideCopy(
                en: "Book park or combo tickets 1–7 days ahead (21:00 CST drop) on bjgyol.com.cn with passport. Inner garden halls close Mondays except holidays. Audio guide excludes tickets.",
                zh: "可提前 1–7 天（每日 21:00 放票）在官方平台凭护照预约大门票或联票；园中园逢周一闭馆（法定节假日除外）。本导览不含门票。",
                fr: "Réservez 1 à 7 jours avant (21 h CST) sur bjgyol.com.cn avec passeport. Pavillons intérieurs fermés le lundi hors jours fériés. Billet non inclus.",
                ja: "1〜7日前（毎日21:00販売）に公式予約サイトでパスポート購入可能。園内一部施設は月曜休館。入場券は含まれません。",
                ru: "Билеты бронируются за 1–7 дней (в 21:00 CST) на bjgyol.com.cn по паспорту. Внутренние павильоны закрыты по понедельникам.",
                es: "Reserva entradas 1–7 días antes (21:00 CST) en bjgyol.com.cn con pasaporte. Pabellones internos cerrados los lunes salvo festivos.",
                ko: "1~7일 전(매일 21:00) 공식 플랫폼에서 여권으로 예매하세요. 원중원 내부 전각은 월요일 휴관(공휴일 제외). 입장권 별도.",
                de: "Tickets 1–7 Tage vorab (21:00 CST) auf bjgyol.com.cn mit Pass buchen. Innere Hallen montags außer an Feiertagen geschlossen."
            ),
            stops: [
                LioAudioGuideStop(
                    id: "bj_yiheyuan_01_kunming_lake",
                    packID: "beijing.summer-palace",
                    placeID: "pl_bj_yiheyuan",
                    order: 1,
                    isPreview: true,
                    geofenceEnabled: true,
                    anchor: LioAudioGuideCoordinate(latitude: 39.999617, longitude: 116.275179, system: .gcj02),
                    triggerRadiusMeters: 200,
                    exitHysteresisMeters: 60,
                    durationSeconds: 160,
                    title: LioAudioGuideCopy(
                        en: "East Palace Gate & Kunming Lake Borrowed Scenery",
                        zh: "东宫门入园与昆明湖借景造园",
                        fr: "Porte Est et paysage emprunté du lac Kunming",
                        ja: "東宮門と昆明湖の「借景」デザイン",
                        ru: "Восточные ворота и «заимствованный пейзаж» озера Куньмин",
                        es: "Puerta Este y paisaje prestado del lago Kunming",
                        ko: "동궁문 입구와 쿤밍호 차경 조경",
                        de: "Ostpalasttor und geliehene Landschaft am Kunming-See"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "How Qing designers brought Hangzhou’s West Lake poetry to Beijing’s western water reservoir.",
                        zh: "清代造园师如何把江南西湖长堤与玉泉山远塔收入京西山水画卷。",
                        fr: "Comment les jardiniers Qing ont recréé l’esprit du lac de l’Ouest au pied des collines de l’Ouest.",
                        ja: "杭州・西湖の情景を北京西郊の貯水池へと昇華させた清代造園の妙。",
                        ru: "Как мастера эпохи Цин перенесли поэтику ханчжоуского озера Сиху в Пекин.",
                        es: "Cómo los diseñadores Qing trajeron la estética del Lago del Oeste de Hangzhou a Pekín.",
                        ko: "청대 조경가들이 항저우 서호의 운치를 베이징 서쪽 호수로 옮겨 놓은 비밀.",
                        de: "Wie Qing-Gartenmeister die Poetik von Hangzhous Westsee nach Peking holten."
                    ),
                    script: LioAudioGuideCopy(
                        en: "Enter through East Palace Gate and walk west until the vast surface of Kunming Lake suddenly opens before you. Modeled after Hangzhou’s West Lake, the lake occupies three quarters of the imperial garden and originally regulated Beijing’s vital western water supply. Notice the classical technique of borrowed scenery: the distant Jade Spring Pagoda and Western Hills beyond the garden wall frame the horizon as if painted onto the same scroll.",
                        zh: "从东宫门步入仁寿殿院落，绕过殿宇向西而行，豁然开朗的昆明湖水面便铺陈在眼前。整座园林四分之三为水面，乾隆时期仿照杭州西湖修筑西堤与石桥，同时兼具调蓄京城西部水源的实用功能。向西南远眺，园外玉泉山古塔与西山叠翠被巧妙纳入视线之中，这正是中国古典园林最见功力的“借景”手法。",
                        fr: "Entrez par la porte du Palais de l’Est et marchez vers l’ouest jusqu’à l’ouverture soudaine du vaste lac Kunming. Inspiré du lac de l’Ouest à Hangzhou, ce plan d’eau couvre les trois quarts du domaine tout en ayant jadis régulé l’approvisionnement hydrique de Pékin. Admirez l’art du « paysage emprunté » : la pagode de la Source de Jade et les collines de l’Ouest au loin prolongent le jardin au-delà de ses murs.",
                        ja: "東宮門から仁寿殿を抜け西へ歩くと、視界いっぱいに広大な昆明湖が開けます。敷地の約4分の3を占めるこの湖は杭州・西湖を模して造られ、北京西部の水利調整という実用面も担っていました。園外の玉泉山の塔や西山の稜線をそのまま庭園の背景に取り込む、中国庭園の伝統技法「借景」をぜひ味わってください。",
                        ru: "Войдите через Восточные дворцовые ворота и пройдите на запад, пока перед вами внезапно не раскроется гладь озера Куньмин. Созданное по образцу ханчжоуского озера Сиху, оно занимает три четверти парка и исторически служило водохранилищем Пекина. Обратите внимание на приём «заимствованного пейзажа»: далёкая пагода на Нефритовом холме и Западные горы за стеной кажутся частью единого свитка.",
                        es: "Entra por la Puerta del Palacio Este y camina hacia el oeste hasta que se abra ante ti la inmensa superficie del lago Kunming. Inspirado en el Lago del Oeste de Hangzhou, ocupa tres cuartas partes del jardín imperial y además regulaba el agua de Pekín. Aprecia la técnica del paisaje prestado: la pagoda lejana y las Colinas del Oeste se integran al fondo como si pertenecieran al propio parque.",
                        ko: "동궁문을 지나 서쪽으로 걸어 나오면 드넓은 쿤밍호 수면이 눈앞에 시원하게 펼쳐집니다. 항저우 서호를 본떠 조성된 이 호수는 정원 면적의 4분의 3을 차지하며 베이징 서쪽 수자원을 조절하는 역할도 맡았습니다. 담장 너머 옥천산 탑과 서산 능선을 정원 풍경 속으로 끌어들이는 전통 ‘차경’ 기법을 눈여겨보세요.",
                        de: "Tritt durch das Ostpalasttor ein und gehe westwärts, bis sich die weite Fläche des Kunming-Sees plötzlich vor dir öffnet. Nach dem Vorbild von Hangzhous Westsee angelegt, nimmt das Wasser drei Viertel des Parks ein und diente einst auch als Wasserreservoir Pekings. Achte auf die klassische Kunst der geliehenen Landschaft: Die ferne Pagode und die Westberge hinter der Mauer verschmelzen optisch mit dem Garten."
                    )
                ),
                LioAudioGuideStop(
                    id: "bj_yiheyuan_02_long_corridor",
                    packID: "beijing.summer-palace",
                    placeID: "pl_bj_yiheyuan",
                    order: 2,
                    isPreview: false,
                    geofenceEnabled: false,
                    anchor: LioAudioGuideCoordinate(latitude: 39.999617, longitude: 116.275179, system: .gcj02),
                    triggerRadiusMeters: 200,
                    exitHysteresisMeters: 60,
                    durationSeconds: 175,
                    title: LioAudioGuideCopy(
                        en: "The Long Corridor & Tower of Buddhist Incense",
                        zh: "长廊彩画长卷与万寿山佛香阁",
                        fr: "Le Long Corridor et la Tour de l’Encens bouddhique",
                        ja: "長廊の彩画ギャラリーと万寿山・仏香閣",
                        ru: "Длинный коридор и Башня благовоний Будды",
                        es: "El Gran Corredor y la Torre de la Fragancia de Buda",
                        ko: "장랑 채화 회랑과 만수산 불향각",
                        de: "Der Lange Wandelgang und der Turm des Buddha-Weihrauchs"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "Walk beneath thousands of Suzhou-style paintings narrating classics, flowers, and landscapes.",
                        zh: "漫步 728 米彩画画廊，仰望万寿山南坡层叠而上的佛香阁中轴。",
                        fr: "Marchez sous des milliers de peintures de style Suzhou au pied de la colline de la Longévité.",
                        ja: "古典物語や花鳥画が並ぶ728mの回廊を歩き、万寿山にそびえる仏香閣を見上げます。",
                        ru: "Пройдите под тысячами сучжоуских росписей у подножия холма Долголетия.",
                        es: "Camina bajo miles de pinturas al estilo de Suzhou al pie de la Colina de la Longevidad.",
                        ko: "고전 서사와 산수화가 그려진 728m 장랑을 걸으며 만수산 불향각을 올려다봅니다.",
                        de: "Spaziere unter tausenden Malereien im Suzhou-Stil am Fuß des Hügels der Langlebigkeit."
                    ),
                    script: LioAudioGuideCopy(
                        en: "Stretching 728 meters along the northern shoreline of Kunming Lake, the Long Corridor shelters visitors from summer sun and autumn rain while framing ever-changing views of water and hill. Look overhead at the beams: over 14,000 Suzhou-style polychrome vignettes depict scenes from Journey to the West, Romance of the Three Kingdoms, and Jiangnan gardens. Midway along the gallery, look straight up Longevity Hill to the octagonal Tower of Buddhist Incense—the vertical crown that unifies the entire lakeside composition.",
                        zh: "蜿蜒于昆明湖北岸的长廊全长 728 米，既能在盛夏遮荫、秋雨避湿，又将湖光山色切割成移步换景的天然画框。抬头细看每一道梁枋，一万四千余幅苏式彩画绘满《西游记》《三国演义》典故与江南山水花鸟，宛如一部悬浮头顶的露天绘本。行至排云门中段仰望万寿山半坡，八面三层四重檐的佛香阁拔地而起，成为统领全园山水构图的视觉巅峰。",
                        fr: "Long de 728 mètres le long de la rive nord du lac Kunming, le Long Corridor protège du soleil et de la pluie tout en cadrant le paysage à chaque pas. Levez la tête vers les poutres : plus de 14 000 scènes peintes dans le style de Suzhou illustrent La Pérégrination vers l’Ouest, Les Trois Royaumes et des jardins du Sud. À mi-parcours, la tour octogonale de l’Encens bouddhique couronne la colline de la Longévité et unifie toute la perspective.",
                        ja: "昆明湖の北岸に沿って全長728メートル続く長廊は、日差しや雨を避けながら歩くたびに変わる湖畔の風景を切り取ります。頭上の梁には1万4千点以上の蘇州式彩画が描かれ、『西遊記』や『三国志』の名場面、江南の花鳥風月が連なります。中ほどから万寿山を見上げれば、八角形の仏香閣が庭園全体の視線を一つにまとめる象徴としてそびえています。",
                        ru: "Длинный коридор протяжённостью 728 метров тянется вдоль северного берега озера Куньмин, укрывая от солнца и дождя и с каждым шагом меняя ракурс на воду. Поднимите взгляд к балкам: более четырнадцати тысяч полихромных росписей в стиле Сучжоу иллюстрируют «Путешествие на Запад», «Троецарствие» и пейзажи юга. В центре маршрута над холмом Долголетия возвышается восьмигранная Башня благовоний Будды — высотная доминанта всего ансамбля.",
                        es: "Con 728 metros a lo largo de la orilla norte del lago Kunming, el Gran Corredor protege del sol y la lluvia mientras enmarca vistas cambiantes del agua. Mira hacia las vigas: más de 14.000 pinturas policromadas al estilo de Suzhou narran Viaje al Oeste, El Romance de los Tres Reinos y flores del sur. A mitad de camino, alza la vista hacia la Colina de la Longevidad: la torre octogonal de la Fragancia de Buda corona y unifica todo el conjunto.",
                        ko: "쿤밍호 북쪽 기슭을 따라 728m 이어지는 장랑은 여름 햇볕과 비를 막아 주면서 걸음마다 달라지는 호수 풍경을 액자처럼 담아냅니다. 머리 위 들보를 올려다보면 서유기, 삼국지, 강남의 산수와 화조를 그린 1만 4천여 점의 소주식 채화가 펼쳐집니다. 회랑 중간에서 만수산을 올려다보면 팔각형 불향각이 호수와 산의 구도를 하나로 묶는 정점으로 솟아 있습니다.",
                        de: "Über 728 Meter zieht sich der Lange Wandelgang am Nordufer des Kunming-Sees entlang, spendet Schatten und rahmt bei jedem Schritt neue Seeblicke ein. Auf den Deckenbalken erzählen über 14.000 Malereien im Suzhou-Stil Szenen aus der Reise nach Westen, den Drei Reichen und südchinesischen Gärten. Auf halbem Weg krönt der achteckige Turm des Buddha-Weihrauchs den Hügel der Langlebigkeit als Mittelpunkt der gesamten Anlage."
                    )
                ),
            ]
        ),

        // 4. Shanghai — Shanghai Museum (East & People's Square)
        LioAudioGuidePack(
            id: "shanghai.museum",
            bookingRuleID: "shanghai.museum-east",
            placeID: "pl_sh_shangbo_dongguan",
            city: .shanghai,
            title: LioAudioGuideCopy(
                en: "Shanghai Museum Dual-Campus Audio Guide (East & People's Square)",
                zh: "上海博物馆双馆语音导览（东馆与人民广场馆）",
                fr: "Audioguide double site du Musée de Shanghai (Est & Place du Peuple)",
                ja: "上海博物館 2館めぐり音声ガイド（東館・人民広場館）",
                ru: "Аудиогид по двум корпусам Шанхайского музея (Восток и Народная площадь)",
                es: "Audioguía de las dos sedes del Museo de Shanghái (Este y Plaza del Pueblo)",
                ko: "상하이 박물관 동관·인민광장관 음성 가이드",
                de: "Audioguide: Shanghai-Museum (Ost- & Volksplatz-Standort)"
            ),
            subtitle: LioAudioGuideCopy(
                en: "Explore world-class ancient bronzes in Pudong East and iconic ding architecture at People’s Square",
                zh: "覆盖浦东东馆青铜雕塑常设精华与人民广场馆“天圆地方”地标建筑",
                fr: "Bronzes antiques à Pudong Est et architecture emblématique en forme de ding à la Place du Peuple",
                ja: "浦東・東館の青銅器・彫刻ギャラリーと人民広場館「天円地方」建築を案内",
                ru: "Шедевры древней бронзы в Восточном корпусе и архитектура сосуда дин на Народной площади",
                es: "Bronces milenarios en Pudong Este y la emblemática arquitectura en la Plaza del Pueblo",
                ko: "푸둥 동관의 청동기·조각 명품과 인민광장관 ‘천원지방’ 건축 이야기",
                de: "Antike Bronzen im Ost-Campus Pudong und die ikonische Architektur am Volksplatz"
            ),
            venueName: LioAudioGuideCopy(
                en: "Shanghai Museum (East & People's Square)",
                zh: "上海博物馆（东馆 / 人民广场馆）",
                fr: "Musée de Shanghai (Est & Place du Peuple)",
                ja: "上海博物館（東館・人民広場館）",
                ru: "Шанхайский музей (Восток / Народная площадь)",
                es: "Museo de Shanghái (Este y Plaza del Pueblo)",
                ko: "상하이 박물관 (동관 / 인민광장관)",
                de: "Shanghai-Museum (Ost & Volksplatz)"
            ),
            officialOnly: true,
            partnerLinks: false,
            includesTicket: false,
            officialTicketURL: URL(string: "https://reservation.shanghaimuseum.net/")!,
            officialChannelName: LioAudioGuideCopy(
                en: "Shanghai Museum Official Reservation Portal",
                zh: "上海博物馆官方预约入口",
                fr: "Portail officiel de réservation du Musée de Shanghai",
                ja: "上海博物館 公式予約ポータル",
                ru: "Официальный портал бронирования Шанхайского музея",
                es: "Portal oficial de reservas del Museo de Shanghái",
                ko: "상하이 박물관 공식 예약 포털",
                de: "Offizielles Reservierungsportal Shanghai-Museum"
            ),
            officialBookingNote: LioAudioGuideCopy(
                en: "East Campus (closed Tuesdays) allows walk-in entry with original ID for regular galleries; People’s Square (closed Mondays) follows exhibition ticket notices on reservation.shanghaimuseum.net. Audio guide excludes tickets.",
                zh: "东馆常设展常规周二闭馆、持有效证件入馆（探索宫/数字馆需预约）；人民广场馆常规周一闭馆，特展以官方公告为准。本语音导览不含门票。",
                fr: "Site Est fermé le mardi (entrée avec pièce d’identité pour les galeries permanentes) ; Place du Peuple fermé le lundi. Consultez reservation.shanghaimuseum.net. Billet non inclus.",
                ja: "東館は火曜休館（常設展は本人確認書類で入場、一部特別エリアは要予約）、人民広場館は月曜休館。入場手配は公式窓口にて。",
                ru: "Восточный корпус закрыт по вторникам (вход по оригиналу действующего удостоверения личности, часть залов по записи), Народная площадь — по понедельникам. Билет отдельно.",
                es: "Sede Este cerrada los martes (acceso con documento de identidad oficial original para salas permanentes); Plaza del Pueblo cerrada los lunes. Consulta reservation.shanghaimuseum.net.",
                ko: "동관은 화요일 휴관(상설전 유효한 신분증 원본 지참 입장, 일부 체험관 예약 필요), 인민광장관은 월요일 휴관입니다. 입장권은 공식 사이트를 확인하세요.",
                de: "Ost-Standort dienstags geschlossen (Ausweis/Reisepass mitbringen), Volksplatz montags geschlossen. Offizielle Hinweise unter reservation.shanghaimuseum.net."
            ),
            stops: [
                LioAudioGuideStop(
                    id: "sh_museum_01_east_bronzes",
                    packID: "shanghai.museum",
                    placeID: "pl_sh_shangbo_dongguan",
                    order: 1,
                    isPreview: true,
                    geofenceEnabled: true,
                    anchor: LioAudioGuideCoordinate(latitude: 31.219913, longitude: 121.538745, system: .gcj02),
                    triggerRadiusMeters: 160,
                    exitHysteresisMeters: 60,
                    durationSeconds: 170,
                    title: LioAudioGuideCopy(
                        en: "Shanghai Museum East: Ancient Bronzes & Sculpture",
                        zh: "上博东馆：青铜馆与古代雕塑精华",
                        fr: "Musée de Shanghai Est : bronzes antiques et sculptures",
                        ja: "上海博物館東館：古代青銅器と彫刻コレクション",
                        ru: "Восточный корпус: залы древней бронзы и скульптуры",
                        es: "Museo de Shanghái Este: bronces antiguos y escultura",
                        ko: "상하이 박물관 동관: 고대 청동기·조각 명품관",
                        de: "Shanghai-Museum Ost: Antike Bronzen und Skulpturen"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "Trace Da Ke Ding’s 290-character Western Zhou inscription and luminous bronze casting mastery.",
                        zh: "在浦东世纪大道新馆细赏大克鼎 290 字西周铭文与历代佛教石刻。",
                        fr: "Découvrez l’inscription de 290 caractères du tripode Da Ke et les sculptures anciennes à Pudong.",
                        ja: "大克鼎に刻まれた290字の西周銘文と、東館の開放的な展示空間を味わいます。",
                        ru: "Изучите 290 иероглифов на треножнике Да Кэ и каменную скульптуру в новом корпусе Пудуна.",
                        es: "Explora los 290 caracteres inscritos en el caldero Da Ke y la escultura clásica en Pudong.",
                        ko: "대극정에 새겨진 290자 서주 명문과 푸둥 동관의 조각 컬렉션을 감상합니다.",
                        de: "Entdecke die 290 Zeichen lange Inschrift des Da-Ke-Dreifußes und alte Skulpturen in Pudong."
                    ),
                    script: LioAudioGuideCopy(
                        en: "Welcome to Shanghai Museum East on Century Avenue in Pudong, designed as the flagship home for the museum’s renowned permanent collections of ancient Chinese art. Start in the Bronze Gallery with the Western Zhou Da Ke Ding: inside its bowl runs a 290-character inscription recording land grants, honors, and ancestral devotion. Unlike dimly lit vaults of the past, the East Campus pairs climate-controlled glass cases with daylight-filled sculpture halls so you can inspect stone carving chisel marks up close.",
                        zh: "欢迎来到浦东世纪大道旁的上海博物馆东馆，这里集中呈现上博久负盛名的中国古代艺术常设通史展陈。首推一楼青铜馆的镇馆之宝“大克鼎”：鼎腹内壁铸有 290 字工整西周铭文，详述贵族受赏田土与缅怀祖德的礼制细节。与传统封闭展厅不同，东馆将恒湿低反光展柜与自然采光雕塑空间巧妙结合，让你近距离欣赏古代金石铸造与雕刻刀法。",
                        fr: "Bienvenue au Musée de Shanghai Est, sur l’avenue du Siècle à Pudong, nouvel écrin des collections permanentes d’art chinois ancien. Commencez dans la galerie des bronzes devant le grand tripode Da Ke des Zhou occidentaux, dont la paroi interne porte 290 caractères gravés relatant donations et hommages ancestraux. Grâce aux vitrines antireflets et aux galeries de sculpture baignées de lumière naturelle, chaque détail de ciselure devient parfaitement lisible.",
                        ja: "浦東・世紀大道沿いに誕生した上海博物館東館へようこそ。ここは中国古代美術の常設コレクションを網羅する拠点です。まず青銅館で西周時代の名宝「大克鼎」をご覧ください。内壁に鋳込まれた290文字の銘文が、当時の封土授与と祖先祭祀を克明に伝えます。低反射ガラスと自然光を取り入れた彫刻展示室により、石仏や青銅文様の繊細な細工まで間近に鑑賞できます。",
                        ru: "Добро пожаловать в Восточный корпус Шанхайского музея на проспекте Века в Пудуне — главный дом постоянной коллекции древнего китайского искусства. Начните в зале бронзы у западночжоуского треножника Да Кэ: на его внутренней стенке отлита надпись из 290 иероглифов о пожалованиях и почитании предков. Антибликовые витрины и светлые залы скульптуры позволяют рассмотреть тончайшую резьбу и литьё на расстоянии вытянутой руки.",
                        es: "Bienvenido al Museo de Shanghái Este, en la Avenida del Siglo de Pudong, sede principal de las colecciones permanentes de arte antiguo chino. Comienza en la galería de bronces ante el caldero Da Ke de la dinastía Zhou Occidental: su interior conserva 290 caracteres sobre tierras concedidas y memoria familiar. Sus vitrinas antirreflejo y salas de escultura iluminadas con luz natural permiten observar de cerca cada trazo del cincel antiguo.",
                        ko: "푸둥 세기대로에 자리한 상하이 박물관 동관에 오신 것을 환영합니다. 이곳은 중국 고대 미술 상설 컬렉션의 핵심 공간입니다. 청동관에서 서주 시대의 보물 ‘대극정’부터 살펴보세요. 그릇 안쪽에 새겨진 290자의 정갈한 명문이 토지 하사와 조상 제례의 기록을 생생히 전합니다. 저반사 유리 진열장과 자연광이 스며드는 조각실 덕분에 세밀한 주조 문양과 조각 솜씨를 가까이서 감상할 수 있습니다.",
                        de: "Willkommen im Shanghai-Museum Ost an der Century Avenue in Pudong, der Hauptbühne für die weltberühmten Sammlungen alter chinesischer Kunst. Beginne in der Bronzegalerie beim West-Zhou-Dreifuß Da Ke: Im Inneren berichten 290 gegossene Schriftzeichen von Landvergaben und Ahnenverehrung. Entspiegelte Vitrinen und lichtdurchflutete Skulpturensäle lassen selbst feinste Meißelspuren aus nächster Nähe erkennen."
                    )
                ),
                LioAudioGuideStop(
                    id: "sh_museum_02_peoples_square",
                    packID: "shanghai.museum",
                    placeID: "pl_sh_shangbo_renmin",
                    order: 2,
                    isPreview: false,
                    geofenceEnabled: true,
                    anchor: LioAudioGuideCoordinate(latitude: 31.228231, longitude: 121.475480, system: .gcj02),
                    triggerRadiusMeters: 160,
                    exitHysteresisMeters: 60,
                    durationSeconds: 155,
                    title: LioAudioGuideCopy(
                        en: "People's Square Campus: Round Heaven, Square Earth",
                        zh: "人民广场馆：“天圆地方”建筑与特展地标",
                        fr: "Site de la Place du Peuple : ciel rond et terre carrée",
                        ja: "人民広場館：「天円地方」建築と国際特別展の舞台",
                        ru: "Корпус на Народной площади: круглое небо и квадратная земля",
                        es: "Sede Plaza del Pueblo: cielo redondo y tierra cuadrada",
                        ko: "인민광장관: ‘천원지방’ 건축과 특별전 명소",
                        de: "Standort Volksplatz: Runder Himmel, quadratische Erde"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "Why the 1996 landmark echoes an ancient bronze tripod and anchors downtown Shanghai’s special exhibitions.",
                        zh: "解读 1996 年落成的青铜鼎形现代地标及其“对话世界”国际大展定位。",
                        fr: "Pourquoi l’édifice de 1996 évoque un bronze ding et accueille les grandes expositions internationales.",
                        ja: "古代青銅器「鼎」を模した建築意匠と、世界の文明をつなぐ特別展の役割を紹介。",
                        ru: "Как здание 1996 года повторяет форму бронзового сосуда дин и принимает мировые выставки.",
                        es: "Por qué el edificio de 1996 evoca un bronce ding y alberga grandes exposiciones internacionales.",
                        ko: "청동 솥 ‘정’을 형상화한 1996년 건축미와 세계 문명 특별전의 무대를 소개합니다.",
                        de: "Wie der Bau von 1996 ein Bronzegefäß zitiert und internationale Sonderausstellungen beherbergt."
                    ),
                    script: LioAudioGuideCopy(
                        en: "Standing in the green heart of People’s Square, Shanghai Museum’s classic downtown building was conceived as a modern monument to Chinese cosmology: a circular dome over a square base, expressing “round heaven and square earth.” From across the plaza, the arched roof handles echo the silhouette of an ancient bronze ding vessel. With major permanent antiquities now showcased in Pudong East, this People’s Square landmark focuses on flagship global civilization exhibitions right beside Nanjing Road.",
                        zh: "矗立于人民广场绿荫核心的上海博物馆人民广场馆，建筑外观巧妙化用中国传统宇宙观“天圆地方”：方正基座之上托起圆形穹顶。从广场远看，屋顶四道弧形拱耳宛如一座巍然屹立的古代青铜巨鼎。随着常设通史展陈主阵地迁往浦东东馆，这座紧邻南京路的经典地标如今聚焦“对话世界”国际文明大展与专题艺术特展。",
                        fr: "Au cœur verdoyant de la Place du Peuple, le bâtiment historique du Musée de Shanghai traduit la cosmologie chinoise classique : un dôme circulaire posé sur une base carrée, image du « ciel rond et de la terre carrée ». Depuis l’esplanade, les arches du toit rappellent les anses d’un antique récipient en bronze ding. Alors que le site Est accueille les grandes galeries permanentes, ce repère central se consacre aux expositions internationales majeures.",
                        ja: "緑豊かな人民広場の中央に立つ上海博物館・人民広場館は、四角い基壇に円形の屋根を載せた中国古来の宇宙観「天円地方」を現代建築で表現しています。広場から眺めると、屋上のアーチが古代青銅器「鼎（かなえ）」のシルエットを思わせます。常設の中国古代美術は東館が主軸となり、南京路に近いこちらは世界文明をテーマとする大型特別展の舞台として親しまれています。",
                        ru: "В зелёном центре Народной площади классическое здание Шанхайского музея воплощает древнюю китайскую космологию: круглый купол на квадратном основании — образ «круглого неба и квадратной земли». Издали арки на крыше напоминают ручки ритуального бронзового сосуда дин. После открытия Восточного корпуса этот центральный музей рядом с Нанкинской улицей стал площадкой для крупных международных выставок.",
                        es: "En el corazón verde de la Plaza del Pueblo, el edificio clásico del Museo de Shanghái encarna la cosmología tradicional china: cúpula circular sobre base cuadrada, símbolo de «cielo redondo y tierra cuadrada». Desde la plaza, los arcos del tejado evocan las asas de un antiguo caldero de bronce ding. Con las grandes salas permanentes en Pudong Este, esta sede céntrica brilla ahora con exposiciones internacionales junto a Nanjing Road.",
                        ko: "인민광장 녹지 한가운데 자리한 상하이 박물관 인민광장관은 네모난 기단 위에 둥근 지붕을 얹어 ‘하늘은 둥글고 땅은 네모나다’는 천원지방의 우주관을 구현했습니다. 광장에서 바라보면 지붕의 아치 구조가 고대 청동 솥 ‘정’의 윤곽을 떠올리게 합니다. 주요 상설전은 푸둥 동관이 맡고, 난징루와 가까운 이곳은 세계 문명 대형 특별전의 중심 무대로 운영됩니다.",
                        de: "Im grünen Herzen des Volksplatzes übersetzt der klassische Bau des Shanghai-Museums traditionelle Kosmologie in moderne Architektur: eine runde Kuppel über quadratischem Sockel für „runder Himmel, quadratische Erde“. Vom Platz aus erinnern die Dachbögen an die Henkel eines antiken Bronzegefäßes. Während der Ost-Campus die großen Dauerausstellungen zeigt, widmet sich dieses Haus nahe der Nanjing Road hochkarätigen Sonderausstellungen."
                    )
                ),
            ]
        ),

        // 5. Xi'an — Emperor Qinshihuang's Mausoleum Site Museum (Terracotta Warriors)
        LioAudioGuidePack(
            id: "xian.qin-mausoleum-museum",
            bookingRuleID: "xian.qin-mausoleum-museum",
            placeID: "pl_xa_qinshihuang_diling",
            city: .xian,
            title: LioAudioGuideCopy(
                en: "Terracotta Warriors & Qin Mausoleum Audio Guide",
                zh: "秦始皇兵马俑军阵与工匠语音导览",
                fr: "Audioguide de l’Armée de terre cuite et du mausolée Qin",
                ja: "秦始皇帝陵・兵馬俑 軍陣と職人技の音声ガイド",
                ru: "Аудиогид по Терракотовой армии и мавзолею Цинь Шихуанди",
                es: "Audioguía de los Guerreros de Terracota y el Mausoleo Qin",
                ko: "진시황 병마용 군진과 장인 공방 음성 가이드",
                de: "Audioguide: Terrakotta-Armee und Qin-Mausoleum"
            ),
            subtitle: LioAudioGuideCopy(
                en: "Decode Pit 1’s battle array, individualized faces, and Qin modular bronze workshops",
                zh: "读懂一号坑东方军阵、千人千面陶塑与秦代标准化兵器作坊",
                fr: "Décryptez la formation de la fosse 1, les visages uniques et les ateliers modulaires des Qin",
                ja: "1号坑の戦闘隊形、一人ひとり異なる表情、秦の標準化工房を読み解く",
                ru: "Боевой строй ямы №1, индивидуальные лица и стандартизированные мастерские Цинь",
                es: "Descifra la formación del foso 1, rostros únicos y talleres estandarizados Qin",
                ko: "1호갱 전투 진형, 각기 다른 표정, 진나라 표준화 병기 공방 해설",
                de: "Gefechtsordnung in Grube 1, individuelle Gesichter und standardisierte Qin-Werkstätten"
            ),
            venueName: LioAudioGuideCopy(
                en: "Emperor Qinshihuang's Mausoleum Site Museum",
                zh: "秦始皇帝陵博物院（兵马俑）",
                fr: "Armée de terre cuite (Musée du mausolée Qin)",
                ja: "秦始皇帝陵博物院（兵馬俑）",
                ru: "Музей мавзолея Цинь Шихуанди (Терракотовая армия)",
                es: "Museo del Mausoleo del Emperador Qinshihuang (Guerreros de Terracota)",
                ko: "진시황 병마용 박물관",
                de: "Terrakotta-Armee (Mausoleum des Kaisers Qin Shihuang)"
            ),
            officialOnly: true,
            partnerLinks: false,
            includesTicket: false,
            officialTicketURL: URL(string: "https://www.bmy.com.cn/guide.html")!,
            officialChannelName: LioAudioGuideCopy(
                en: "Emperor Qinshihuang's Mausoleum Site Museum Official Guide",
                zh: "秦始皇帝陵博物院官网",
                fr: "Site officiel du Musée du mausolée de Qin Shi Huang",
                ja: "秦始皇帝陵博物院 公式サイト",
                ru: "Официальный сайт музея Терракотовой армии",
                es: "Sitio oficial del Museo del Mausoleo Qin",
                ko: "진시황제릉박물원 공식 사이트",
                de: "Offizielle Website Museum der Terrakotta-Armee"
            ),
            officialBookingNote: LioAudioGuideCopy(
                en: "Real-name booking required via official site bmy.com.cn or official WeChat with passport (daily cap 65,000). Check same-day hours at entrance. Audio guide excludes tickets.",
                zh: "须通过秦始皇帝陵博物院官网或官方微信公众号凭护照实名预约（日限流 6.5 万人）。本语音导览不含门票，无第三方代理链。",
                fr: "Réservation nominative obligatoire sur bmy.com.cn ou WeChat officiel avec passeport (plafond 65 000 visiteurs/jour). Billet non inclus.",
                ja: "公式サイトまたは公式WeChatでパスポート実名予約が必要です（1日上限6.5万人）。本音声ガイドに入場券は含まれません。",
                ru: "Обязательно именное бронирование по паспорту на bmy.com.cn (лимит 65 000 человек в день). Входной билет не включён.",
                es: "Reserva nominal obligatoria con pasaporte en bmy.com.cn o WeChat oficial (límite diario 65.000). La audioguía no incluye entrada.",
                ko: "공식 사이트(bmy.com.cn) 또는 공식 위챗에서 여권 실명 예약이 필수입니다(일일 6.5만 명 제한). 입장권 별도.",
                de: "Namentliche Buchung mit Pass über bmy.com.cn oder offizielles WeChat erforderlich (Tageslimit 65.000). Eintrittskarte nicht enthalten."
            ),
            stops: [
                LioAudioGuideStop(
                    id: "xa_qin_01_pit1_vanguard",
                    packID: "xian.qin-mausoleum-museum",
                    placeID: "pl_xa_qinshihuang_diling",
                    order: 1,
                    isPreview: true,
                    geofenceEnabled: true,
                    anchor: LioAudioGuideCoordinate(latitude: 34.386299, longitude: 109.282057, system: .gcj02),
                    triggerRadiusMeters: 200,
                    exitHysteresisMeters: 60,
                    durationSeconds: 185,
                    title: LioAudioGuideCopy(
                        en: "Pit 1 Vanguard & East-Facing Qin Battle Order",
                        zh: "一号坑东方先锋军阵与千人千面",
                        fr: "Avant-garde de la fosse 1 et ordre de bataille vers l’est",
                        ja: "1号坑の前衛軍陣と東を向く秦軍の陣形",
                        ru: "Авангард ямы №1 и обращённый на восток строй Цинь",
                        es: "Vanguardia del foso 1 y orden de batalla hacia el este",
                        ko: "1호갱 선봉 진형과 동쪽을 향한 진나라 군단",
                        de: "Vorhut in Grube 1 und ostwärts gerichtete Qin-Formation"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "Why thousands of life-size infantry face east and how armor plates reveal military rank.",
                        zh: "为何数千真人比例陶俑面朝东方？看发髻、甲片与手势如何区分兵种军阶。",
                        fr: "Pourquoi l’infanterie grandeur nature fait face à l’est et comment l’armure révèle chaque grade.",
                        ja: "等身大の兵士がすべて東を向く理由と、髪型・鎧・姿勢から読み解く階級差。",
                        ru: "Почему тысячи воинов в натуральную величину смотрят на восток и как доспехи выдают ранг.",
                        es: "Por qué miles de soldados miran al este y cómo las armaduras revelan el rango militar.",
                        ko: "실물 크기 병마용이 동쪽을 향한 이유와 갑옷·상투로 읽는 계급 체계.",
                        de: "Warum tausende lebensgroße Krieger nach Osten blicken und Rüstungen den Rang verraten."
                    ),
                    script: LioAudioGuideCopy(
                        en: "As you step onto the viewing gallery of Pit 1, notice that the entire subterranean infantry regiment faces due east—toward the six rival kingdoms conquered by China’s First Emperor in 221 BCE. Three rows of unarmored crossbowmen form a swift vanguard ahead of armored pikemen and horse-drawn chariots sheltered between rammed-earth corridors. Zoom your gaze onto individual faces: modular clay bodies were hand-finished with distinct mustaches, topknots, ear shapes, and expressions so no two warriors look alike.",
                        zh: "踏入一号坑观景回廊，你会立即发现整支地下步兵主力整齐面朝正东——那正是公元前 221 年秦始皇统一天下的东方六国方向。最前排三列轻装弩兵担当机动先锋，身后夯土隔墙之间整齐列阵着身披札甲的长矛步兵与战车方阵。细看陶俑眉眼胡须与发髻：工匠在标准化模制躯干之上逐一手工精修面部神态，造就了两千多年前“千人千面”的震撼雕塑群像。",
                        fr: "En entrant sur la galerie de la fosse 1, remarquez que toute l’infanterie souterraine fait face à l’est, en direction des six royaumes rivaux unifiés par le Premier Empereur en 221 av. J.-C. Trois rangées d’arbalétriers légers forment l’avant-garde devant les fantassins cuirassés et les chars répartis entre des murs de terre battue. Observez chaque visage : sur des corps assemblés par modules, les artisans modelaient à la main moustaches, chignons et expressions uniques.",
                        ja: "1号坑の観覧デッキに立つと、地下に整列する数千の兵士が一斉に東を向いていることに気づきます。紀元前221年に始皇帝が統一した東方六国の方向です。最前列の軽装弩兵が機動的な先鋒を担い、背後の版築壁の間には鎧をまとった歩兵と戦車隊が続きます。パーツを組み合わせた体の上に、職人が髭や髪型、表情を手仕事で仕上げたため、同じ顔は二つとありません。",
                        ru: "Выйдя на смотровую галерею ямы №1, обратите внимание, что всё подземное войско обращено строго на восток — в сторону шести царств, объединённых Первым императором в 221 году до н. э. Три шеренги лёгких арбалетчиков идут в авангарде перед тяжеловооружённой пехотой и колесницами в коридорах из утрамбованной земли. Вглядитесь в лица: на собранных по модулям фигурах мастера вручную лепили усы, причёски и мимику, делая каждого воина неповторимым.",
                        es: "Al asomarte a la galería del foso 1, observa que todo el regimiento subterráneo mira hacia el este, hacia los seis reinos unificados por el Primer Emperador en el 221 a. C. Tres filas de ballesteros sin armadura forman la vanguardia delante de la infantería acorazada y los carros alineados entre muros de tierra compactada. Fíjate en los rostros: sobre cuerpos modulares, los artesanos moldeaban a mano bigotes, moños y expresiones para que ningún guerrero sea igual.",
                        ko: "1호갱 관람 회랑에 들어서면 수천 명의 지하 군단이 모두 정동쪽을 향하고 있음을 알 수 있습니다. 기원전 221년 진시황이 통일한 동쪽 여섯 나라 방향입니다. 맨 앞 세 줄의 경장 노병이 기동 선봉을 맡고, 그 뒤 판축 벽 사이로 갑옷 입은 보병과 전차 부대가 질서 정연하게 배치되었습니다. 표준 틀로 빚은 몸체에 장인들이 수염·상투·표정을 일일이 손으로 다듬어 똑같은 얼굴이 하나도 없습니다.",
                        de: "Beim Betreten der Galerie von Grube 1 fällt sofort auf, dass das gesamte unterirdische Heer streng nach Osten blickt — dorthin, wo der Erste Kaiser 221 v. Chr. die sechs Rivalenreiche vereinte. Drei Reihen ungepanzerter Armbrustschützen bilden die schnelle Vorhut vor gepanzerter Infanterie und Streitwagen zwischen Stampflehmwänden. Schau genau in die Gesichter: Auf modular gefertigten Körpern formten Handwerker Bärte, Haarknoten und Mimik einzeln von Hand."
                    )
                ),
                LioAudioGuideStop(
                    id: "xa_qin_02_workshops_pigment",
                    packID: "xian.qin-mausoleum-museum",
                    placeID: "pl_xa_qinshihuang_diling",
                    order: 2,
                    isPreview: false,
                    geofenceEnabled: false,
                    anchor: LioAudioGuideCoordinate(latitude: 34.386299, longitude: 109.282057, system: .gcj02),
                    triggerRadiusMeters: 200,
                    exitHysteresisMeters: 60,
                    durationSeconds: 175,
                    title: LioAudioGuideCopy(
                        en: "Pits 2 & 3: Kneeling Archers, Color & Artisan Stamps",
                        zh: "二三号坑：跪射俑、彩绘遗痕与物勒工名",
                        fr: "Fosses 2 et 3 : archers agenouillés, pigments et sceaux d’artisans",
                        ja: "2・3号坑：跪射俑・鮮やかな彩色痕跡・職人の刻印",
                        ru: "Ямы №2 и №3: коленопреклонённые лучники, краски и клейма мастеров",
                        es: "Fosos 2 y 3: arqueros arrodillados, pigmentos y sellos de artesanos",
                        ko: "2·3호갱: 궤사병, 채색 흔적과 장인 실명 각인",
                        de: "Gruben 2 & 3: Kniende Bogenschützen, Pigmente & Meisterstempel"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "Discover once-vivid mineral paints, purple lacquer chemistry, and Qin quality-control inscriptions.",
                        zh: "走近保存最完整的绿面跪射俑，探寻秦代矿物彩绘与工匠责任刻名制度。",
                        fr: "Découvrez les pigments minéraux disparus et le système de contrôle qualité signé par chaque potier.",
                        ja: "かつて極彩色だった顔料の科学と、職人の名を刻む秦の品質管理制度を解説します。",
                        ru: "Узнайте о некогда ярких минеральных красках и системе именного контроля качества мастеров Цинь.",
                        es: "Descubre los pigmentos minerales perdidos y las firmas de control de calidad de los alfareros Qin.",
                        ko: "본래 화려했던 광물 채색과 장인 이름을 새긴 진나라 품질 책임제를 살펴봅니다.",
                        de: "Entdecke einst leuchtende Mineralfarben und das gestempelte Qualitätswesen der Qin-Töpfer."
                    ),
                    script: LioAudioGuideCopy(
                        en: "Continue to Pit 2’s close-up glass cases to meet the celebrated Kneeling Archer—the most intact figure discovered, complete with intricate shoe-sole tread patterns. Today the warriors appear earth-gray, yet every figure was once painted over raw lacquer in vivid vermilion, malachite green, and synthetic Han purple before rapid humidity loss curled the lacquer upon exposure. Hidden beneath armor hems and arms, master potters stamped their own names—an early quality-control rule holding every workshop accountable to the imperial court.",
                        zh: "步入二号坑精品展柜，近距离端详出土时最为完好的跪射俑——甚至连他鞋底细密针脚纹路都清晰可见。如今我们看到的陶俑多呈青灰色，但两千年前每一尊都曾以生漆打底、施以朱砂红、石绿与“中国紫”等明艳彩绘，只是出土后漆层失水卷曲才令色彩迅速褪去。更令人惊叹的是，陶俑衣摆隐蔽处常刻有制陶工匠姓名，这是秦代“物勒工名”质量溯源制度的真实物证。",
                        fr: "Poursuivez vers les vitrines de la fosse 2 devant le célèbre archer agenouillé, la statue la mieux préservée, jusqu’aux coutures gravées sous sa semelle. S’ils paraissent aujourd’hui gris terre, tous les guerriers étaient jadis peints sur laque en vermillon, vert malachite et pourpre synthétique avant que l’air sec n’écaille la couche picturale. Sous les pans d’armure, les potiers gravaient leur nom : un système impérial de traçabilité rendant chaque atelier responsable de sa qualité.",
                        ja: "2号坑の展示ケースでは、ほぼ完全な姿で出土した「跪射俑」を間近に見ることができます。靴底の縫い目模様まで精巧に刻まれています。現在は素焼きの色に見えますが、本来は漆の下地に朱色・緑・紫などの顔料で鮮やかに彩色されており、発掘直後の乾燥で漆層が剥がれ落ちました。鎧の裾など目立たない場所には職人の名が刻まれ、秦王朝の厳格な品質責任制度「物勒工名」を物語っています。",
                        ru: "В витринах ямы №2 рассмотрите знаменитого коленопреклонённого лучника — самую сохранную статую, вплоть до узора протектора на подошве его обуви. Сегодня воины выглядят серо-глиняными, но некогда каждый был покрыт лаком и расписан киноварью, малахитовой зеленью и древним синтетическим пурпуром. В скрытых местах под доспехами гончары ставили именные клейма — ранняя система контроля качества, делавшая каждую мастерскую лично ответственной.",
                        es: "Avanza a las vitrinas del foso 2 para ver al célebre arquero arrodillado, la figura mejor conservada, incluso con las puntadas talladas en la suela. Aunque hoy parecen de barro gris, todos estuvieron pintados sobre laca con bermellón, verde malaquita y púrpura mineral antes de desprenderse al secarse el aire. Bajo los bordes de la armadura, cada alfarero estampaba su nombre como estricto control de calidad imperial.",
                        ko: "2호갱 단독 진열장에서는 신발 밑창의 바느질 무늬까지 온전히 남은 유명한 궤사병을 가까이서 볼 수 있습니다. 지금은 흙빛으로 보이지만 본래는 옻칠 바탕 위에 주홍·공작석 녹색·보라색 광물 안료로 화려하게 채색되어 있었고, 발굴 직후 건조로 칠이 벗겨졌습니다. 갑옷 자락 안쪽에는 도공의 이름이 새겨져 있어, 제작 책임을 끝까지 묻던 진나라의 품질 관리 제도를 생생히 증명합니다.",
                        de: "In den Vitrinen von Grube 2 begegnest du dem berühmten Knienden Bogenschützen — der am vollständigsten erhaltenen Figur bis hin zum Sohlenprofil. Heute erscheinen die Krieger tonfarben, doch einst leuchteten sie auf Lackschichten in Zinnoberrot, Malachitgrün und synthetischem Purpur, bevor trockene Luft den Lack ablöste. Versteckt unter Rüstungssäumen stempelten Töpfermeister ihre Namen als frühes kaiserliches Qualitäts- und Haftungssystem."
                    )
                ),
            ]
        ),

        // 6. Xi'an — Shaanxi History Museum
        LioAudioGuidePack(
            id: "xian.shaanxi-history-museum",
            bookingRuleID: "xian.shaanxi-history-museum",
            placeID: "pl_xa_shaanxi_lishi_bowuguan",
            city: .xian,
            title: LioAudioGuideCopy(
                en: "Shaanxi History Museum: Thirteen Dynasties Audio Guide",
                zh: "陕西历史博物馆：周秦汉唐十三朝语音导览",
                fr: "Musée d’histoire du Shaanxi : audioguide des treize dynasties",
                ja: "陝西歴史博物館：周・秦・漢・唐 十三王朝の音声ガイド",
                ru: "Исторический музей Шэньси: аудиогид по тринадцати династиям",
                es: "Museo de Historia de Shaanxi: audioguía de trece dinastías",
                ko: "산시 역사박물관: 주·진·한·당 13왕조 음성 가이드",
                de: "Historisches Museum Shaanxi: Audioguide der 13 Dynastien"
            ),
            subtitle: LioAudioGuideCopy(
                en: "From Western Zhou bronzes to cosmopolitan Tang gold, silver, and Silk Road treasures",
                zh: "由西周礼乐青铜一路行至盛唐何家村金银器与长安丝路瑰宝",
                fr: "Des bronzes Zhou occidentaux aux trésors d’or et d’argent de la Chang’an des Tang",
                ja: "西周青銅器から盛唐・何家村の金銀器と国際都市長安の至宝へ",
                ru: "От бронзы Западной Чжоу к золоту, серебру и шёлковой роскоши танской Чанъани",
                es: "De los bronces Zhou Occidentales al oro, la plata y los tesoros Tang de Chang’an",
                ko: "서주 청동기에서 성당 시기 허자춘 금은기와 장안 실크로드 보물까지",
                de: "Von West-Zhou-Bronzen bis zu Gold-, Silber- und Seidenstraßenschätzen der Tang-Zeit"
            ),
            venueName: LioAudioGuideCopy(
                en: "Shaanxi History Museum",
                zh: "陕西历史博物馆",
                fr: "Musée d’histoire du Shaanxi (Xiaozhai)",
                ja: "陝西歴史博物館（小寨館）",
                ru: "Исторический музей провинции Шэньси",
                es: "Museo de Historia de Shaanxi",
                ko: "산시 역사박물관",
                de: "Historisches Museum Shaanxi"
            ),
            officialOnly: true,
            partnerLinks: false,
            includesTicket: false,
            officialTicketURL: URL(string: "https://www.sxhm.com/guide.html")!,
            officialChannelName: LioAudioGuideCopy(
                en: "Shaanxi History Museum Official Guide",
                zh: "陕西历史博物馆官网",
                fr: "Site officiel du Musée d’histoire du Shaanxi",
                ja: "陝西歴史博物館 公式サイト",
                ru: "Официальный сайт Исторического музея Шэньси",
                es: "Sitio oficial del Museo de Historia de Shaanxi",
                ko: "산시 역사박물관 공식 사이트",
                de: "Offizielle Website Historisches Museum Shaanxi"
            ),
            officialBookingNote: LioAudioGuideCopy(
                en: "Xiaozhai main museum requires free booking 5 days ahead at 17:00 CST via official WeChat (passport accepted; closed Mondays). Separate Qinhan Gallery accepts walk-in ID entry (closed Tuesdays). Audio guide excludes tickets.",
                zh: "小寨本馆需提前 5 天 17:00 通过官方微信公众号凭护照实名预约（周一闭馆）；秦汉馆散客可持有效证件免预约入馆（周二闭馆）。本导览不含门票。",
                fr: "Le site principal de Xiaozhai exige une réservation gratuite 5 jours avant à 17 h (CST) sur WeChat officiel (fermé lundi). L’annexe Qinhan accepte l’entrée sans réservation avec passeport (fermée mardi).",
                ja: "小寨本館は5日前の17:00に公式WeChatでパスポート無料予約が必要（月曜休館）。秦漢館は個人ならパスポート提示で予約不要（火曜休館）。",
                ru: "Основное здание Сяочжай требует бесплатной брони за 5 дней в 17:00 (CST) через официальный WeChat (выходной — понедельник). Корпус Циньхань принимает по паспорту без записи (выходной — вторник).",
                es: "La sede principal Xiaozhai requiere reserva gratuita 5 días antes a las 17:00 CST en WeChat oficial (cerrado lunes). La galería Qinhan permite entrada con pasaporte sin reserva (cerrada martes).",
                ko: "샤오자이 본관은 5일 전 17:00 공식 위챗에서 여권 무료 예약이 필요합니다(월요일 휴관). 친한관은 개인 여권 현장 입장 가능(화요일 휴관).",
                de: "Hauptbau Xiaozhai: kostenlose Buchung 5 Tage vorab um 17:00 CST im offiziellen WeChat (montags zu). Qinhan-Galerie: Direkteintritt mit Reisepass (dienstags zu)."
            ),
            stops: [
                LioAudioGuideStop(
                    id: "xa_sxhm_01_zhou_qin_han",
                    packID: "xian.shaanxi-history-museum",
                    placeID: "pl_xa_shaanxi_lishi_bowuguan",
                    order: 1,
                    isPreview: true,
                    geofenceEnabled: true,
                    anchor: LioAudioGuideCoordinate(latitude: 34.224199, longitude: 108.955044, system: .gcj02),
                    triggerRadiusMeters: 160,
                    exitHysteresisMeters: 60,
                    durationSeconds: 170,
                    title: LioAudioGuideCopy(
                        en: "Zhou, Qin & Han: Blueprint of Imperial Chang'an",
                        zh: "周秦汉文明：关中帝都的制度源流",
                        fr: "Zhou, Qin et Han : les fondations de Chang’an",
                        ja: "周・秦・漢：古都長安の制度と文化の礎",
                        ru: "Чжоу, Цинь и Хань: фундамент императорской Чанъани",
                        es: "Zhou, Qin y Han: cimientos imperiales de Chang’an",
                        ko: "주·진·한 문명: 제국 장안의 제도적 뿌리",
                        de: "Zhou, Qin & Han: Das Fundament des kaiserlichen Chang’an"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "See how Guanzhong’s fertile river basin birthed ritual bronzes, unified script, and Silk Road envoys.",
                        zh: "从西周礼乐重器、秦代度量衡与书同文，看汉长安如何开启丝绸之路。",
                        fr: "Comment le bassin du Guanzhong vit naître bronzes rituels, écriture unifiée et émissaires de la Route de la soie.",
                        ja: "関中盆地で花開いた西周の礼制、秦の統一規格、漢のシルクロード使節をたどります。",
                        ru: "Как долина Гуаньчжун подарила ритуальную бронзу, единую письменность и дипломатию Шёлкового пути.",
                        es: "Cómo la cuenca de Guanzhong dio origen a bronces rituales, escritura unificada y enviados de la Ruta de la Seda.",
                        ko: "관중 분지에서 탄생한 서주 예기, 진의 통일 문자, 한나라 실크로드 사절의 여정.",
                        de: "Wie das Guanzhong-Becken Ritualbronzen, Einheitsschrift und Seidenstraßen-Gesandte hervorbrachte."
                    ),
                    script: LioAudioGuideCopy(
                        en: "Set inside a Tang-inspired courtyard complex near Giant Wild Goose Pagoda, Shaanxi History Museum tells why the Guanzhong basin served as imperial capital for thirteen dynasties. Begin with Western Zhou bronzes that established China’s enduring ideals of ritual harmony, then compare Qin bronze weights and axle measures that standardized a continental empire. In the Han rooms, bronze galloping horses and official seals mark Zhang Qian’s diplomatic missions west, opening the overland Silk Road from Chang’an.",
                        zh: "大雁塔西侧这座仿唐四合院建筑群，正是读懂关中盆地何以成为十三朝古都的绝佳课堂。先从西周青铜礼器感受“制礼作乐”的秩序雏形，再对比秦展厅里统一度量衡的铜权、诏版与标准车轨。步入汉代展区，矫健的青铜车马与西域官印见证了张骞凿空西域，正式从汉长安推开联通欧亚的丝绸之路大门。",
                        fr: "Abrité dans un complexe inspiré de l’architecture Tang près de la Grande Pagode de l’Oie sauvage, le musée explique pourquoi le bassin du Guanzhong fut capitale de treize dynasties. Commencez par les bronzes des Zhou occidentaux, puis observez les poids et mesures Qin qui unifièrent l’empire. Dans les salles Han, chevaux en bronze et sceaux officiels célèbrent les missions diplomatiques de Zhang Qian ouvrant la Route de la soie depuis Chang’an.",
                        ja: "大雁塔のほど近く、唐代建築の意匠を取り入れた陝西歴史博物館では、関中盆地が13王朝の都となった理由が鮮やかに見えてきます。西周の青銅礼器から始まり、秦の度量衡統一を示す分銅や詔版へと進むと、国家統一の歩みが実感できます。続く漢の展示室では、張騫の西域遠征とシルクロード開通を物語る青銅馬や官印が目を引きます。",
                        ru: "Расположенный в павильонах в духе династии Тан неподалёку от Большой пагоды диких гусей, музей раскрывает, почему долина Гуаньчжун стала столицей тринадцати династий. Начните с бронзы Западной Чжоу, затем сравните эталоны мер и весов Цинь, объединившие огромную державу. В залах Хань бронзовые кони и печати напоминают о посольстве Чжан Цяня, открывшем Великий шёлковый путь из Чанъани.",
                        es: "Ubicado en un conjunto de inspiración Tang cerca de la Gran Pagoda del Ganso Salvaje, este museo revela por qué la cuenca de Guanzhong fue capital de trece dinastías. Empieza con los bronces Zhou Occidentales y compáralos con las pesas y medidas Qin que unificaron el imperio. En las salas Han, caballos de bronce y sellos oficiales recuerdan las misiones de Zhang Qian que abrieron la Ruta de la Seda desde Chang’an.",
                        ko: "대안탑 서쪽 당나라 양식 전각에 자리한 산시 역사박물관은 관중 분지가 13개 왕조의 수도가 된 이유를 들려줍니다. 서주 청동 예기에서 질서의 출발을 보고, 진나라 도량형 표준 추와 조판에서 제국 통일의 기틀을 확인하세요. 한나라 전시실의 청동 준마와 관인은 장건의 서역 개척과 장안에서 시작된 실크로드의 서막을 보여 줍니다.",
                        de: "In einer im Tang-Stil gestalteten Hofanlage nahe der Großen Wildganspagode zeigt das Museum, warum das Guanzhong-Becken Hauptstadt von dreizehn Dynastien war. Beginne bei den West-Zhou-Bronzen und vergleiche danach Qin-Gewichte und Maße, mit denen ein ganzes Reich vereinheitlicht wurde. In den Han-Sälen erinnern Bronzepferde und Siegel an Zhang Qians Gesandtschaften, die von Chang’an aus die Seidenstraße öffneten."
                    )
                ),
                LioAudioGuideStop(
                    id: "xa_sxhm_02_tang_treasures",
                    packID: "xian.shaanxi-history-museum",
                    placeID: "pl_xa_shaanxi_lishi_bowuguan",
                    order: 2,
                    isPreview: false,
                    geofenceEnabled: false,
                    anchor: LioAudioGuideCoordinate(latitude: 34.224199, longitude: 108.955044, system: .gcj02),
                    triggerRadiusMeters: 160,
                    exitHysteresisMeters: 60,
                    durationSeconds: 185,
                    title: LioAudioGuideCopy(
                        en: "Cosmopolitan Tang Chang'an & Hejiacun Hoard",
                        zh: "盛唐气象：何家村遗宝与鎏金舞马衔杯",
                        fr: "Chang’an cosmopolite des Tang et trésor de Hejiacun",
                        ja: "国際都市・唐長安と何家村の金銀至宝",
                        ru: "Космополитичная Чанъань эпохи Тан и клад Хэцзяцунь",
                        es: "La cosmopolita Chang’an Tang y el tesoro de Hejiacun",
                        ko: "국제도시 당 장안과 허자춘 금은 보물",
                        de: "Weltoffenes Tang-Chang’an und der Schatz von Hejiacun"
                    ),
                    summary: LioAudioGuideCopy(
                        en: "Admire the agate beast-head rhyton, dancing-horse silver flask, and Sogdian goldwork.",
                        zh: "聚焦镶金兽首玛瑙杯、鎏金舞马衔杯纹银壶与丝路胡风金银细工。",
                        fr: "Admirez le rhyton en agate à tête d’animal, la gourde d’argent au cheval dansant et l’orfèvrerie sogdienne.",
                        ja: "獣首瑪瑙杯や舞馬銀壺に宿るペルシャ・ソグド美術と盛唐工芸の融合を解説します。",
                        ru: "Полюбуйтесь агатовым ритоном, серебряной флягой с танцующим конём и согдийской чеканкой.",
                        es: "Admira el ritón de ágata con cabeza animal, la cantimplora del caballo danzante y la orfebrería sogdiana.",
                        ko: "수수마노배와 무마은호에 담긴 페르시아·소그드 양식과 당대 세공 예술.",
                        de: "Bewundere das Achat-Trinkhorn, die Silberflasche mit tanzendem Pferd und sogdische Goldschmiedekunst."
                    ),
                    script: LioAudioGuideCopy(
                        en: "Step into the Tang dynasty galleries and the Hejiacun Hoard to experience eighth-century Chang’an—then the world’s largest cosmopolitan metropolis of over one million residents. Look closely at the carved banded-agate beast-head drinking horn tipped with gold: its rhyton form traces back to Persian and Mediterranean banquets, reimagined by Tang lapidaries. Beside it, a gilt-silver leather-shaped flask portrays an imperial horse kneeling with a wine cup in its mouth—fusing steppe nomadic motifs with Tang court celebration.",
                        zh: "走进盛唐展厅与何家村窖藏珍宝馆，仿佛重回八世纪人口逾百万的世界大都会长安。细赏俏色巧雕的镶金兽首玛瑙杯：这种角形来通杯造型流行于西亚与地中海宴饮文化，经由丝路传入长安后被唐代玉工赋予极致华彩。一旁的鎏金舞马衔杯纹银壶仿照游牧皮囊轮廓，壶身骏马口衔酒杯屈膝祝寿，将塞外风尚与宫廷雅乐完美融为一体。",
                        fr: "Entrez dans les salles Tang et le trésor de Hejiacun pour ressentir la Chang’an du VIIIe siècle, métropole cosmopolite de plus d’un million d’habitants. Observez le rhyton en agate veinée terminé par une tête animale dorée : cette coupe venue des banquets perses et méditerranéens fut réinventée par les artisans Tang. À ses côtés, une gourde en argent doré figure un cheval impérial tenant une coupe entre ses dents, mêlant héritage nomade et faste de cour.",
                        ja: "唐代展示室と何家村遺宝コーナーでは、8世紀に人口100万人を超えた国際都市・長安の華やぎを体感できます。金細工を施した「鑲金獣首瑪瑙杯」は、ペルシャや地中海世界の角杯リュトンの造形に唐の職人が高度な彫刻技を重ねた名品です。隣の「鎏金舞馬銜杯紋銀壺」は遊牧民の革袋を模した銀器に杯を咥えて舞う馬を刻み、東西文化が溶け合う盛唐の美意識を映します。",
                        ru: "В залах эпохи Тан и сокровищнице клада Хэцзяцунь оживает Чанъань VIII века — крупнейший мегаполис мира с населением свыше миллиона жителей. Присмотритесь к агатовому ритону с золотой звериной головой: форма этого пиршественного сосуда пришла из Персии и Средиземноморья и заиграла по-новому в руках танских мастеров. Рядом серебряная фляга в форме кочевого бурдюка изображает императорского коня с чашей вина — сплав степных традиций и придворного блеска.",
                        es: "Entra en las salas Tang y en el tesoro de Hejiacun para sentir la Chang’an del siglo VIII, metrópoli cosmopolita de más de un millón de habitantes. Observa el ritón de ágata veteada rematado en oro: su forma de copa de banquete llegó desde Persia y el Mediterráneo para cobrar nueva vida en los talleres Tang. Junto a él, una cantimplora de plata dorada muestra un caballo imperial con una copa de vino, fundiendo estética nómada y esplendor cortesano.",
                        ko: "당나라 전시실과 허자춘 보물실에 들어서면 8세기 인구 100만 명이 넘던 세계 최대 국제도시 장안의 활기가 되살아납니다. 금을 입힌 수수마노배를 자세히 보세요. 페르시아와 지중해 연회 문화에서 전해진 뿔잔 양식이 당대 장인의 솜씨로 새롭게 피어났습니다. 옆의 유금 무마은호는 유목민의 가죽 물병 형태에 술잔을 물고 춤추는 말을 새겨 초원 문화와 궁정 예술의 조화를 보여 줍니다.",
                        de: "In den Tang-Sälen und beim Schatz von Hejiacun wird das Chang’an des 8. Jahrhunderts lebendig — damals die weltoffenste Millionenmetropole der Erde. Betrachte das geschnitzte Achat-Trinkhorn mit goldener Tierkopfspitze: Diese persisch-mediterrane Rhyton-Form erhielt in Tang-Werkstätten neuen Glanz. Daneben zeigt eine vergoldete Silberflasche in Gestalt eines Nomadenschlauchs ein tanzendes Kaiserpferd mit Weinbecher — Steppenmotiv und Hofkultur in Vollendung."
                    )
                ),
            ]
        ),
    ]

    public static func packs(for city: LioAudioGuideCity) -> [LioAudioGuidePack] {
        packs.filter { $0.city == city }
    }

    public static func pack(id: String) -> LioAudioGuidePack? {
        packs.first { $0.id == id }
    }

    public static func stop(id: String) -> (pack: LioAudioGuidePack, stop: LioAudioGuideStop)? {
        for pack in packs {
            if let stop = pack.stops.first(where: { $0.id == id }) {
                return (pack, stop)
            }
        }
        return nil
    }

    /// Built-in 6 flagship packs verified once per process (eliminates repeated engine-init full-text scans).
    public static let verifiedFlagshipPacks: [LioAudioGuidePack] = packs.filter(LioAudioGuideCompliance.isPackCompliant)

    public static var allGeofencedStops: [LioAudioGuideStop] {
        packs.flatMap(\.geofencedStops)
    }

    // MARK: - Bundled Curated Museum-Grade Tours (20 Cities · 44 Routes · 372 Waypoints · 20 Flagship 8-Lang Routes)

    public static var bundledToursURL: URL? {
        Bundle.module.url(forResource: "LioAudioGuideTours.v1", withExtension: "json")
    }

    public static func decodeTourCatalog(from data: Data) throws -> LioAudioGuideTourCatalog {
        try JSONDecoder().decode(LioAudioGuideTourCatalog.self, from: data)
    }

    private static let cachedBundledTourCatalog: LioAudioGuideTourCatalog? = {
        guard let url = bundledToursURL,
              let data = try? Data(contentsOf: url),
              let catalog = try? decodeTourCatalog(from: data) else {
            return nil
        }
        return catalog
    }()

    public static var deepTourCorpusSHA256: String? {
        cachedBundledTourCatalog?.corpusSHA256
    }

    public static var deepTourI18nSHA256: String? {
        cachedBundledTourCatalog?.i18nSHA256
    }

    /// Single-pass compliance validation & bridging for bundled 20-city deep tours (zero duplicate full-corpus scans).
    private static let cachedValidatedDeepTourBundle: (tours: [LioAudioGuideTourPack], packs: [LioAudioGuidePack]) = {
        guard let catalog = cachedBundledTourCatalog else { return ([], []) }
        var validatedTours: [LioAudioGuideTourPack] = []
        var bridgedPacks: [LioAudioGuidePack] = []
        for bundle in catalog.cities {
            guard bundle.compliance.adr0018Compliant,
                  !bundle.compliance.partnerLinks,
                  !bundle.compliance.ticketIncluded,
                  !bundle.compliance.medicalClaims,
                  !LioAudioGuideCompliance.containsForbiddenTicketOrOTA(bundle.compliance.commercialDisclosureEN),
                  !LioAudioGuideCompliance.containsForbiddenTicketOrOTA(bundle.compliance.commercialDisclosureZH),
                  !LioAudioGuideCompliance.containsForbiddenSteering(bundle.compliance.commercialDisclosureEN),
                  !LioAudioGuideCompliance.containsForbiddenSteering(bundle.compliance.commercialDisclosureZH),
                  !LioAudioGuideCompliance.containsInternalEngineeringCode(bundle.compliance.commercialDisclosureEN),
                  !LioAudioGuideCompliance.containsInternalEngineeringCode(bundle.compliance.commercialDisclosureZH) else {
                continue
            }
            for tour in bundle.tours where LioAudioGuideCompliance.isTourPackCompliant(tour) {
                if let bridged = tour.toAudioGuidePack() {
                    validatedTours.append(tour)
                    bridgedPacks.append(bridged)
                }
            }
        }
        return (validatedTours, bridgedPacks)
    }()

    /// Compliance-filtered `#KB33` deep tours loaded once from `LioAudioGuideTours.v1.json` (fail-closed).
    public static var deepTours: [LioAudioGuideTourPack] {
        cachedValidatedDeepTourBundle.tours
    }

    public static func deepTours(for city: LioAudioGuideCity) -> [LioAudioGuideTourPack] {
        deepTours.filter { $0.city == city }
    }

    /// Curated `#KB33` deep tours bridged into `LioAudioGuidePack` instances (validated once in `cachedValidatedDeepTourBundle`).
    public static var deepTourPacks: [LioAudioGuidePack] {
        cachedValidatedDeepTourBundle.packs
    }

    /// Background off-main-thread loader for `LioAudioGuideTours.v1.json` so `@MainActor` UI stays responsive.
    public static func loadBundledDeepTourPacksAsync() async -> [LioAudioGuidePack] {
        await Task.detached(priority: .utility) {
            Self.deepTourPacks
        }.value
    }

    public static func deepTourPacks(for city: LioAudioGuideCity) -> [LioAudioGuidePack] {
        deepTourPacks.filter { $0.city == city }
    }

    public static func deepTourPack(id: String) -> LioAudioGuidePack? {
        deepTourPacks.first { $0.id == id }
    }

    /// All 186 verified CC0-1.0 Wikidata WGS-84 waypoints projected locally to GCJ-02 for on-device geofencing (HK/Macau unshifted).
    public static var allDeepTourGeofencedStops: [LioAudioGuideStop] {
        deepTourPacks.flatMap(\.geofencedStops)
    }

    /// Combined catalog (6 flagship 8-language landmark packs + 44 curated deep city routes across 20 cities).
    public static var allPacks: [LioAudioGuidePack] {
        packs + deepTourPacks
    }
}
