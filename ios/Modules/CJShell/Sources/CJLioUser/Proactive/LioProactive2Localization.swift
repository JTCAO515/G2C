import Foundation

/// Complete, idiomatic 8-language localization catalog for Build 114 Proactive 2.0 (Refs #2969).
/// Every entry provides all 8 runtime languages (`en`, `zh-Hans`, `fr-FR`, `ja-JP`, `ru-RU`, `es`, `ko-KR`, `de-DE`)
/// with zero placeholder tokens, zero binary `.text(en, zh)`, and strict ADR-0018/0020 objective wording.
public enum LioProactive2Localization {
    public static let hubTitle = LioProactive2Copy(
        en: "Proactive Care 2.0",
        zh: "行中主动关怀 2.0",
        fr: "Assistance proactive 2.0",
        ja: "旅中プロアクティブ支援 2.0",
        ru: "Проактивная помощь 2.0",
        es: "Asistencia proactiva 2.0",
        ko: "여행 중 선제 케어 2.0",
        de: "Proaktive Reisehilfe 2.0"
    )

    public static let offlineSurvivalBanner = LioProactive2Copy(
        en: "Captive Wi-Fi or offline detected (1.8s) · Switched to Offline Survival Pack",
        zh: "检测到认证假联网或断网（1.8s 熔断）· 已自动切换离线生存包",
        fr: "Portail Wi-Fi ou hors ligne détecté (1,8 s) · Mode survie hors ligne activé",
        ja: "認証Wi-Fiまたはオフラインを1.8秒で検知 · オフライン生存パックへ切替済み",
        ru: "Обнаружен портал Wi-Fi или офлайн (1,8 с) · Включён офлайн-пакет",
        es: "Portal Wi-Fi o sin conexión detectado (1,8 s) · Paquete sin conexión activado",
        ko: "인증 포털 Wi-Fi 또는 오프라인 감지(1.8초) · 오프라인 생존 팩으로 전환됨",
        de: "Captive-Wi-Fi oder offline erkannt (1,8 Sek.) · Offline-Notfallpaket aktiv"
    )

    public static let quietHoursActiveBanner = LioProactive2Copy(
        en: "Quiet hours active (22:00–07:30) · Only critical P0/P1 alerts break through",
        zh: "静默防打扰生效中（22:00–07:30）· 仅关键 P0/P1 履约提醒穿透",
        fr: "Heures silencieuses actives (22 h–7 h 30) · Seules les alertes P0/P1 passent",
        ja: "おやすみ時間中（22:00–07:30）· 重要なP0/P1通知のみ通知します",
        ru: "Тихие часы активны (22:00–07:30) · Проходят только срочные P0/P1",
        es: "Horario silencioso activo (22:00–07:30) · Solo pasan alertas P0/P1",
        ko: "방해 금지 시간(22:00–07:30) · 중요 P0/P1 알림만 표시됩니다",
        de: "Ruhezeit aktiv (22:00–07:30) · Nur kritische P0/P1-Hinweise dringen durch"
    )

    public static let dismissAction = LioProactive2Copy(
        en: "Got it",
        zh: "知道了",
        fr: "Compris",
        ja: "確認しました",
        ru: "Понятно",
        es: "Entendido",
        ko: "확인했어요",
        de: "Verstanden"
    )

    public static let muteKindAction = LioProactive2Copy(
        en: "Stop showing this type",
        zh: "不再提醒此类",
        fr: "Ne plus afficher ce type",
        ja: "この種類の通知を停止",
        ru: "Больше не показывать этот тип",
        es: "No volver a mostrar este tipo",
        ko: "이 유형 다시 보지 않기",
        de: "Diesen Typ nicht mehr anzeigen"
    )

    public static let downgradePrompt = LioProactive2Copy(
        en: "Switch this alert type to in-app only?",
        zh: "是否将此类提醒改为仅在 App 内显示？",
        fr: "Passer ce type d’alerte en affichage dans l’app uniquement ?",
        ja: "この通知をアプリ内表示のみに切り替えますか？",
        ru: "Перевести этот тип уведомлений только в приложение?",
        es: "¿Cambiar este tipo de aviso a solo dentro de la app?",
        ko: "이 알림 유형을 앱 내 표시 전용으로 전환할까요?",
        de: "Diesen Hinweistyp auf „Nur in der App“ umstellen?"
    )

    public static let zeroPIIBadge = LioProactive2Copy(
        en: "Zero PII",
        zh: "零隐私泄露",
        fr: "Zéro donnée personnelle",
        ja: "個人情報ゼロ",
        ru: "Без ПДн",
        es: "Cero datos personales",
        ko: "개인정보 제로",
        de: "Keine PII"
    )

    public static let offlineReadyBadge = LioProactive2Copy(
        en: "Offline Ready",
        zh: "离线可用",
        fr: "Prêt hors ligne",
        ja: "オフライン対応",
        ru: "Работает офлайн",
        es: "Listo sin conexión",
        ko: "오프라인 가능",
        de: "Offline bereit"
    )

    public static let officialZeroCommissionBadge = LioProactive2Copy(
        en: "100% Free · Official Direct Link",
        zh: "100% 免费 · 官方零佣金直达",
        fr: "100 % gratuit · Lien officiel direct",
        ja: "完全無料 · 公式直結リンク",
        ru: "100% бесплатно · Прямая официальная ссылка",
        es: "100 % gratis · Enlace oficial directo",
        ko: "100% 무료 · 공식 직통 링크",
        de: "100 % kostenlos · Offizieller Direktlink"
    )

    public static let manualLaneShortLockScreen = LioProactive2Copy(
        en: "Manual lane (rightmost)",
        zh: "最右侧人工通道",
        fr: "Voie manuelle (à droite)",
        ja: "右端の有人通路",
        ru: "Правый ручной проход",
        es: "Carril manual (derecha)",
        ko: "맨 오른쪽 유인 통로",
        de: "Manueller Durchgang rechts"
    )

    public static let manualPassportLaneHint = LioProactive2Copy(
        en: "Scan physical passport · If e-gate fails, use rightmost Manual Channel",
        zh: "刷实体护照 · 闸机未开请直接走最右侧人工通道",
        fr: "Scannez le passeport physique · Sinon voie manuelle tout à droite",
        ja: "実物パスポートをスキャン · 開かなければ右端の有人通路へ",
        ru: "Сканируйте паспорт · Если не открылся, идите в правый ручной проход",
        es: "Escanea tu pasaporte físico · Si falla, usa el carril manual a la derecha",
        ko: "실물 여권 스캔 · 자동 개찰구 미인식 시 맨 오른쪽 유인 통로 이용",
        de: "Physischen Pass scannen · Sonst den manuellen Durchgang ganz rechts nutzen"
    )

    public static let checkOverheadLEDColor = LioProactive2Copy(
        en: "Check overhead LED screen for platform floor color",
        zh: "抬头看站台上方 LED 屏幕提示的地标颜色",
        fr: "Vérifiez la couleur sur l’écran LED au-dessus du quai",
        ja: "ホーム上のLED電光掲示板で乗車位置の色を確認",
        ru: "Проверьте цвет разметки на верхнем LED-табло платформы",
        es: "Mira la pantalla LED superior para confirmar el color del andén",
        ko: "승강장 상단 LED 전광판의 탑승 위치 색상을 확인하세요",
        de: "Farbe der Bodenmarkierung auf der LED-Anzeige über dem Bahnsteig prüfen"
    )

    public static let retryProbeAction = LioProactive2Copy(
        en: "Retry 1.8s connectivity check",
        zh: "重新 1.8s 测速",
        fr: "Relancer le test 1,8 s",
        ja: "1.8秒接続チェックを再試行",
        ru: "Повторить проверку 1,8 с",
        es: "Reintentar prueba de 1,8 s",
        ko: "1.8초 연결 상태 재확인",
        de: "1,8-Sek.-Verbindungstest wiederholen"
    )

    public static let hotelAutoRegisteredTitle = LioProactive2Copy(
        en: "Staying at a hotel",
        zh: "我住正规酒店",
        fr: "Je loge à l’hôtel",
        ja: "ホテルに宿泊",
        ru: "Проживание в отеле",
        es: "Me alojo en un hotel",
        ko: "호텔 투숙",
        de: "Aufenthalt im Hotel"
    )

    public static let homestayManualRegistrationTitle = LioProactive2Copy(
        en: "Homestay / private home",
        zh: "住民宿 / 亲友家",
        fr: "Chez l’habitant / logement privé",
        ja: "民宿・親族宅に宿泊",
        ru: "Апартаменты / у знакомых",
        es: "Alojamiento privado / casa",
        ko: "민박 / 지인 집 숙박",
        de: "Privatunterkunft / Freunde"
    )

    public static let hotelAutoRegisteredNote = LioProactive2Copy(
        en: "Licensed hotels automatically submit your passport registration at check-in. No extra police visit is required.",
        zh: "正规涉外酒店办理入住刷护照时自动完成法定住宿登记，无需自行前往派出所。",
        fr: "Les hôtels agréés transmettent automatiquement votre enregistrement au check-in avec votre passeport.",
        ja: "正規ホテルではチェックイン時のパスポート提示で法定宿泊登記が自動完了します。",
        ru: "Лицензированные отели автоматически регистрируют ваш паспорт при заселении.",
        es: "Los hoteles autorizados registran tu pasaporte automáticamente al hacer el check-in.",
        ko: "정식 호텔은 체크인 시 여권 스캔으로 법정 숙박 등록을 자동 처리합니다.",
        de: "Lizenzierte Hotels melden deinen Reisepass beim Check-in automatisch an — kein zusätzlicher Behördengang nötig."
    )

    public static let homestay24hRequiredNote = LioProactive2Copy(
        en: "Mandatory within 24h (free): register online at s.nia.gov.cn or NIA 12367, or visit the local police station with your passport and host details (fine up to ¥2,000 if missed).",
        zh: "依法须在入住后 24 小时内免费完成登记：可通过全国统一 s.nia.gov.cn / 移民局 12367 线上办理，或持护照与房东材料赴派出所（逾期可处警告及最高 ¥2,000 罚款）。",
        fr: "Obligatoire sous 24 h (gratuit) : inscrivez-vous en ligne sur s.nia.gov.cn ou NIA 12367, ou au commissariat local avec votre passeport (amende jusqu’à 2 000 ¥).",
        ja: "入国後24時間以内の無料登録が法定で必須です。s.nia.gov.cn / 移民局12367でオンライン申請するか、パスポートと家主書類を持参し派出所へ（未登録は最高2,000元罰金）。",
        ru: "Обязательно за 24 ч (бесплатно): зарегистрируйтесь онлайн на s.nia.gov.cn или через NIA 12367 либо в местном отделении полиции (штраф до 2 000 ¥).",
        es: "Obligatorio en 24 h (gratis): regístrate en s.nia.gov.cn o NIA 12367, o acude a la comisaría local con tu pasaporte y datos del anfitrión (multa de hasta 2 000 ¥).",
        ko: "입주 후 24시간 내 무료 등록이 법정 의무입니다: s.nia.gov.cn 또는 12367 온라인 등록이나 여권·호스트 서류를 지참해 파출소 방문(미등록 시 최대 2,000위안 과태료).",
        de: "Pflicht innerhalb von 24 Std. (kostenlos): online über s.nia.gov.cn oder NIA 12367 oder bei der lokalen Polizeiwache mit Pass und Gastgeberdaten (Bußgeld bis 2.000 ¥)."
    )

    public static func title(for scenario: LioProactive2ScenarioID) -> LioProactive2Copy {
        switch scenario {
        case .s01FlightDelayMidnight:
            return LioProactive2Copy(
                en: "Flight delayed past midnight · Hold your hotel room",
                zh: "航班延误跨午夜 · 一键生成晚到留房沟通卡",
                fr: "Vol retardé après minuit · Maintien de votre chambre",
                ja: "深夜到着の遅延 · ホテル遅着連絡カード",
                ru: "Рейс задерживается за полночь · Сохранить бронь отеля",
                es: "Vuelo retrasado tras medianoche · Mantener habitación",
                ko: "자정 이후 항공편 지연 · 호텔 늦은 체크인 유지 카드",
                de: "Flug nach Mitternacht verspätet · Hotelzimmer sichern"
            )
        case .s02WeatherIndoorSwap:
            return LioProactive2Copy(
                en: "Severe rain or heat in 2h · Indoor backup nearby",
                zh: "未来 2 小时暴雨/高温 · 同商圈室内替代方案",
                fr: "Pluie forte ou chaleur sous 2 h · Alternative intérieure",
                ja: "2時間以内の豪雨・猛暑 · 同エリア屋内代替案",
                ru: "Ливень или жара через 2 ч · Крытая замена рядом",
                es: "Lluvia fuerte o calor en 2 h · Plan interior cercano",
                ko: "2시간 내 폭우·폭염 경보 · 인근 실내 대체 일정",
                de: "Starkregen oder Hitze in 2 Std. · Indoor-Alternative"
            )
        case .s03TicketDropAlarm15m:
            return LioProactive2Copy(
                en: "Venue tickets open in 15m · AlarmKit official drop",
                zh: "顶级场馆放票前 15 分钟 · 穿透静音官方直达",
                fr: "Billets ouverts dans 15 min · Alarme officielle AlarmKit",
                ja: "公式チケット発売15分前 · AlarmKit静音突破アラーム",
                ru: "Билеты откроются через 15 мин · Будильник AlarmKit",
                es: "Entradas en 15 min · Alarma oficial AlarmKit",
                ko: "공식 티켓 오픈 15분 전 · AlarmKit 무음 돌파 알람",
                de: "Tickets in 15 Min. · Offizieller AlarmKit-Wecker"
            )
        case .s04CheckoutEveLuggage:
            return LioProactive2Copy(
                en: "Checkout tomorrow 20:00 · Luggage transfer guide",
                zh: "退房前夜 20:00 · 顺丰寄送 / 轻装行 / 前台寄存",
                fr: "Départ demain 20 h · Guide bagages SF Express",
                ja: "チェックアウト前夜 20:00 · 荷物配送＆預けガイド",
                ru: "Выезд завтра (20:00) · Доставка багажа и хранение",
                es: "Check-out mañana 20:00 · Guía de envío de equipaje",
                ko: "체크아웃 전날 20:00 · 수하물 배송·보관 가이드",
                de: "Check-out morgen 20:00 · Gepäckversand & Rezeption"
            )
        case .s05Transit240hExit:
            return LioProactive2Copy(
                en: "240h transit exit countdown · Verify passport stamp",
                zh: "240h 过境免签离境倒计时 · 核对护照印章与口岸",
                fr: "Compte à rebours transit 240 h · Vérifiez le tampon",
                ja: "240時間トランジット出国カウントダウン · 押印確認",
                ru: "Отсчёт транзита 240 ч · Проверьте штамп в паспорте",
                es: "Cuenta atrás tránsito 240 h · Revisa tu sello",
                ko: "240시간 환승 무비자 출국 카운트다운 · 여권 도장 확인",
                de: "240-Std.-Transit-Countdown · Passstempel prüfen"
            )
        case .s06HSRBoardingT45:
            return LioProactive2Copy(
                en: "HSR departure T-45m · 5-color platform & gate cutoff",
                zh: "高铁发车前 45 分钟 · 5 色站台地标与停检倒计时",
                fr: "TGV J-45 min · Couleur du quai et fermeture d’accès",
                ja: "高速鉄道発車45分前 · 5色ホーム表示＆改札締切",
                ru: "Поезд через 45 мин · 5 цветов перрона и закрытие",
                es: "Tren HSR en 45 min · Andén 5 colores y cierre",
                ko: "고속철 출발 45분 전 · 5색 승강장 표지 및 마감 시간",
                de: "HSR in 45 Min. · 5-Farben-Bahnsteig & Gate-Schluss"
            )
        case .s07ESIMAndCaptiveOffline:
            return LioProactive2Copy(
                en: "eSIM data / 1.8s captive Wi-Fi · Offline Survival Pack",
                zh: "eSIM 余量预警 / 1.8s 假联网自动离线生存包",
                fr: "Data eSIM / Wi-Fi captif 1,8 s · Pack hors ligne",
                ja: "eSIM残量 / 1.8秒認証Wi-Fi検知 · オフライン生存パック",
                ru: "Трафик eSIM / портал Wi-Fi 1,8 с · Офлайн-пакет",
                es: "Datos eSIM / Wi-Fi cautivo 1,8 s · Paquete sin conexión",
                ko: "eSIM 잔량 / 1.8초 포털 Wi-Fi · 오프라인 생존 팩",
                de: "eSIM-Daten / 1,8-Sek.-Captive-Wi-Fi · Offline-Paket"
            )
        case .s08VenueClosureConflict48h:
            return LioProactive2Copy(
                en: "48h red-flag · Venue closure or capacity conflict",
                zh: "提前 48h 标红告警 · 预约场馆闭馆或限流冲突",
                fr: "Alerte 48 h · Fermeture du site ou jauge atteinte",
                ja: "48時間前アラート · 休館日または入場制限の衝突",
                ru: "За 48 ч · Выходной день объекта или ограничение входа",
                es: "Alerta 48 h · Cierre de recinto o aforo limitado",
                ko: "48시간 전 경고 · 예약 장소 휴관일·임시 인원 제한",
                de: "48-Std.-Warnung · Schließtag oder Kapazitätskonflikt"
            )
        case .s09DepartureTaxRefund12h:
            return LioProactive2Copy(
                en: "Departure T-12h · Clear Customs BEFORE checking bags",
                zh: "离境前 12h 退税清单 · 先海关核验再办托运",
                fr: "Départ J-12 h · Douane AVANT d’enregistrer les bagages",
                ja: "出国12時間前免税 · 預け入れ前に必ず税関確認",
                ru: "Вылет через 12 ч · Таможня ДО сдачи багажа",
                es: "Salida en 12 h · Aduanas ANTES de facturar maletas",
                ko: "출국 12시간 전 세금 환급 · 위탁 전 세관 확인 필수",
                de: "Abflug in 12 Std. · Zollprüfung VOR Gepäckaufgabe"
            )
        case .s10LandingFirstHour:
            return LioProactive2Copy(
                en: "First hour in China · 24h registration & ¥200 card rule",
                zh: "落地首小时速查 · 24h 住宿登记与外卡 ¥200 规则",
                fr: "1re heure en Chine · Enregistrement 24 h & seuil 200 ¥",
                ja: "到着1時間ガイド · 24時間宿泊登記＆200元カード規則",
                ru: "Первый час в Китае · Регистрация 24 ч и правило 200 ¥",
                es: "Primera hora en China · Registro 24 h y regla 200 ¥",
                ko: "도착 첫 1시간 가이드 · 24시간 숙박 등록·200위안 규칙",
                de: "Erste Stunde in China · 24-Std.-Meldung & 200-¥-Regel"
            )
        }
    }

    public static func body(for scenario: LioProactive2ScenarioID) -> LioProactive2Copy {
        switch scenario {
        case .s01FlightDelayMidnight:
            return LioProactive2Copy(
                en: "Estimated landing crosses midnight. Send a clear Chinese late-arrival message so the hotel does not cancel as a no-show (room hold terms depend on each hotel).",
                zh: "航班预计落地跨午夜，建议立即发中文晚到说明避免按未到取消首晚房（是否免费留房以各酒店政策为准）。",
                fr: "L’atterrissage estimé passe minuit. Envoyez un message clair en chinois pour éviter une annulation no-show selon la politique de l’hôtel.",
                ja: "到着予定が深夜0時を過ぎます。ノーショー取消を防ぐため、中国語の遅着連絡文をすぐ送付してください（保留規定はホテル準拠）。",
                ru: "Ожидаемая посадка после полуночи. Отправьте в отель сообщение на китайском о позднем заезде, чтобы бронь не отменили.",
                es: "El aterrizaje estimado pasa de medianoche. Envía un aviso en chino al hotel para evitar cancelación por no presentación.",
                ko: "예상 도착이 자정을 넘깁니다. 노쇼 취소를 막기 위해 호텔에 중국어 늦은 도착 메시지를 바로 보내세요.",
                de: "Die geschätzte Landung liegt nach Mitternacht. Sende dem Hotel eine chinesische Nachricht für späten Check-in (Bedingungen je nach Hotel)."
            )
        case .s02WeatherIndoorSwap:
            return LioProactive2Copy(
                en: "Severe rain or extreme heat is forecast within 2 hours for your outdoor stop. Review neutral same-district indoor backups — your trip only changes after you confirm.",
                zh: "未来 2 小时户外站点将遇强降雨或极端高温，已按中立规则筛选同商圈开放室内替代点，仅在你确认 TripDiffCard 后才会修改行程。",
                fr: "Pluie intense ou forte chaleur prévue sous 2 h. Consultez des options intérieures neutres du même quartier — aucune modification sans confirmation.",
                ja: "屋外スポットで2時間以内に豪雨・猛暑予報です。同エリアの屋内代替候補を中立基準で提示します（確認後のみ反映）。",
                ru: "В ближайшие 2 ч прогнозируется ливень или жара. Выберите нейтральную крытую замену рядом — маршрут изменится только после подтверждения.",
                es: "Se prevé lluvia fuerte o calor extremo en 2 h. Revisa opciones interiores neutrales del mismo barrio; solo se aplica si lo confirmas.",
                ko: "야외 일정에 2시간 내 폭우·폭염이 예보되었습니다. 중립 기준 실내 대체지를 확인하고 승인할 때만 일정이 변경됩니다.",
                de: "Für deinen Outdoor-Stopp drohen binnen 2 Std. Starkregen oder Hitze. Prüfe neutrale Indoor-Alternativen im Viertel — Änderung nur nach Bestätigung."
            )
        case .s03TicketDropAlarm15m:
            return LioProactive2Copy(
                en: "Scheduled 15 minutes before official Beijing-time release. Opens the verified official channel directly — 100% free with zero third-party commission.",
                zh: "按北京时间提前 15 分钟穿透静音提醒，同步换算手机当地时间，直达官方购票页，100% 免费零返佣。",
                fr: "Programmé 15 min avant l’ouverture officielle (heure de Pékin). Lien direct officiel — 100 % gratuit, zéro commission.",
                ja: "北京時間の公式発売15分前に静音突破でお知らせ。現地時刻も併記し、公式ページへ無料・手数料ゼロで直結します。",
                ru: "Сработает за 15 мин до официального старта по пекинскому времени. Прямая официальная ссылка — 100% бесплатно и без комиссии.",
                es: "Programado 15 min antes de la venta oficial (hora de Pekín). Enlace oficial directo — 100 % gratis y sin comisiones.",
                ko: "베이징 시간 공식 오픈 15분 전 무음 돌파 알림. 현지 시각을 함께 표시하며 무료·무수수료 공식 채널로 바로 연결합니다.",
                de: "15 Min. vor dem offiziellen Verkaufsstart (Pekinger Zeit). Direkter offizieller Link — 100 % kostenlos, ohne Provision."
            )
        case .s04CheckoutEveLuggage:
            return LioProactive2Copy(
                en: "Keep your physical passport ready, leave your suitcase unlocked for mandatory open-box inspection, never put room numbers on waybills, and keep power banks out of air parcels. Compare SF Express, front-desk help, or Railway 12306 Qingzhuangxing (35km).",
                zh: "备好实体护照实名寄递，先别锁死箱子以便依法开箱验视，严禁写入房号或航空寄递充电宝。中立并列顺丰直送、前台代叫沟通卡与 12306 轻装行（35km 同城）及免费寄存。",
                fr: "Préparez votre passeport, laissez la valise ouverte pour le contrôle légal, n’indiquez aucun numéro de chambre et retirez les batteries externes. Comparez SF Express, la réception ou 12306 Qingzhuangxing (35 km).",
                ja: "実物パスポートを準備し、法定開封検査のため施錠せずにお待ちください。部屋番号記載・モバイルバッテリー空輸は禁止。順豊・フロント依頼・12306軽装行（35km）を比較できます。",
                ru: "Подготовьте паспорт, не закрывайте чемодан до обязательного досмотра, не указывайте номер комнаты и уберите пауэрбанки из авиаотправлений.",
                es: "Ten tu pasaporte listo, no cierres la maleta antes de la inspección obligatoria, no escribas el número de habitación y saca las baterías externas del envío aéreo.",
                ko: "실물 여권을 준비하고 법정 개봉 검사를 위해 캐리어를 잠그지 마세요. 객실 번호 기재 및 보조배터리 항공 발송 금지. 순펑·프런트 도움·12306 경장행(35km)을 비교하세요.",
                de: "Reisepass bereithalten, Koffer für die gesetzliche Öffnungskontrolle nicht verschließen, niemals Zimmernummern angeben und Powerbanks nicht per Luftfracht senden."
            )
        case .s05Transit240hExit:
            return LioProactive2Copy(
                en: "On-device zero-upload 240h transit tracker (57 countries, 65 ports across 24 provinces). Always follow the exact date stamped in your passport; call NIA 12367 if a disruption threatens overstay.",
                zh: "纯端侧零上传 240h 过境免签追踪（57 国、24 省 65 口岸）。一切以护照边检印章日期为准；遇不可抗力恐超期请即拨 NIA 12367。",
                fr: "Suivi local sans envoi pour le transit 240 h (57 pays, 65 ports). Suivez toujours la date du tampon passeport ; appelez le NIA 12367 en cas d’imprévu.",
                ja: "端末内完結の240時間トランジット追跡（57か国・65口岸）。必ずパスポートの入国印日付を優先し、遅延時はNIA 12367へ連絡してください。",
                ru: "Локальный трекер транзита 240 ч без отправки данных (57 стран, 65 пунктов). Главная дата — штамп в паспорте; при форс-мажоре звоните NIA 12367.",
                es: "Seguimiento local sin subida para tránsito 240 h (57 países, 65 puertos). Sigue siempre el sello del pasaporte; llama a NIA 12367 ante imprevistos.",
                ko: "기기 내 전용 240시간 환승 추적(57개국·65개 항구). 반드시 여권 입국 도장 날짜를 우선하며 비상 시 NIA 12367로 연락하세요.",
                de: "Lokaler 240-Std.-Transit-Tracker ohne Upload (57 Länder, 65 Übergänge). Maßgeblich ist der Passstempel; bei Notfällen NIA 12367 anrufen."
            )
        case .s06HSRBoardingT45:
            return LioProactive2Copy(
                en: "Gates close 5 minutes before departure. Scan your physical passport at the e-gate or take the rightmost Manual Channel, then match your coach to the overhead LED platform color.",
                zh: "发车前 5 分钟停止检票。刷实体护照过闸，闸机不认直接走最右侧人工通道；下站台抬头对照 5 色 LED 屏找车厢地标。",
                fr: "Fermeture des portiques 5 min avant le départ. Passez votre passeport physique ou la voie manuelle à droite, puis suivez la couleur LED du quai.",
                ja: "発車5分前に改札締切。実物パスポートで通過するか右端の有人通路へ進み、ホーム上のLED表示色に合わせて号車位置へお並びください。",
                ru: "Посадка закрывается за 5 мин. Пройдите по паспорту или через правый ручной проход и найдите вагон по цвету на верхнем табло.",
                es: "El acceso cierra 5 min antes de salir. Escanea tu pasaporte o usa el carril manual a la derecha y busca el color del andén en la pantalla LED.",
                ko: "출발 5분 전 개찰이 마감됩니다. 실물 여권을 스캔하거나 맨 오른쪽 유인 통로를 이용하고, 상단 LED 색상에 맞춰 승강장 바닥 번호에 줄을 서세요.",
                de: "Gate schließt 5 Min. vor Abfahrt. Physischen Pass scannen oder manuellen Durchgang ganz rechts wählen und Farbe an der LED-Anzeige prüfen."
            )
        case .s07ESIMAndCaptiveOffline:
            return LioProactive2Copy(
                en: "Your encrypted offline vault keeps your hotel driver card, metro maps, emergency numbers, and eSIM Data Roaming steps ready with zero internet connection.",
                zh: "加密离线生存包零网即可调出酒店中文司机卡、41 城地铁图、110/120/12367 急救卡及 eSIM 数据漫游开启 3 步指引。",
                fr: "Votre coffre hors ligne chiffré garde la carte chauffeur d’hôtel, les plans de métro et les étapes d’itinérance eSIM accessibles sans réseau.",
                ja: "暗号化オフラインパックにより、通信なしでもホテル運転手カード・地下鉄路線図・緊急連絡先・eSIMローミング手順を即座に表示できます。",
                ru: "Зашифрованный офлайн-пакет открывает карточку отеля, схемы метро, экстренные номера и инструкцию по роумингу eSIM без сети.",
                es: "Tu bóveda cifrada sin conexión mantiene listos la tarjeta del hotel, planos de metro, emergencias y pasos de itinerancia eSIM sin internet.",
                ko: "암호화된 오프라인 생존 팩에서 인터넷 없이도 호텔 기사 카드, 지하철 노선도, 긴급 번호 및 eSIM 로밍 설정 가이드를 바로 열 수 있습니다.",
                de: "Dein verschlüsselter Offline-Tresor hält Hotel-Fahrerkarte, U-Bahn-Pläne, Notrufnummern und eSIM-Roaming-Schritte ohne Internet bereit."
            )
        case .s08VenueClosureConflict48h:
            return LioProactive2Copy(
                en: "A scheduled museum or landmark conflicts with its closed weekday or an active official capacity advisory. Preview swapping to an open trip day before making any change.",
                zh: "已排期场馆命中常规闭馆日或官方临时管控公告，日历已自动标红。可预览与行程内其他开放日互换，确认后写入。",
                fr: "Un site prévu tombe sur un jour de fermeture ou un avis officiel de jauge. Prévisualisez un échange vers un jour ouvert avant d’appliquer.",
                ja: "予定施設が休館日または公式の入場制限と重複しカレンダーを赤色表示しました。開館日への振替案を確認してから反映できます。",
                ru: "Запланированный объект совпадает с выходным или официальным лимитом входа. Просмотрите перенос на открытый день до подтверждения.",
                es: "Un recinto programado coincide con su cierre habitual o aviso oficial. Previsualiza el cambio a un día abierto antes de guardar.",
                ko: "예정된 장소가 휴관일 또는 공식 임시 제한과 겹쳐 캘린더에 빨간 경고가 표시되었습니다. 개관일 교환안을 확인 후 적용하세요.",
                de: "Ein geplantes Ziel kollidiert mit einem Schließtag oder einer offiziellen Meldung. Prüfe einen Tausch auf einen offenen Tag vor dem Speichern."
            )
        case .s09DepartureTaxRefund12h:
            return LioProactive2Copy(
                en: "Pack checked tax-free goods at the top, keep sealed bags unopened, clear landside Customs BEFORE bag drop, verify your estimated ~9% net refund, and close any 28-day instant-refund card hold.",
                zh: "托运退税品请置于箱顶并保持「一单一包」未拆封，务必先到陆侧海关验核盖章再办托运；核对估算净退约 9% 并完成即买即退 28 天预授权核销。",
                fr: "Placez les achats détaxés en haut du bagage sans ouvrir les sacs scellés, passez la douane AVANT l’enregistrement et clôturez toute préautorisation 28 jours.",
                ja: "預け入れ免税品はスーツケース上部に未開封のまま収納し、必ず受託前に出発ロビー税関で確認を受けてください（即買即退は28日以内消込）。",
                ru: "Положите запечатанные покупки Tax-Free сверху, пройдите таможню ДО сдачи багажа, сверьте расчётный возврат (~9%) и закройте преавторизацию за 28 дней.",
                es: "Coloca los artículos Tax-Free sellados arriba, pasa por Aduanas ANTES de facturar, revisa el reembolso neto (~9 %) y libera la retención de 28 días.",
                ko: "위탁 면세품은 미개봉 상태로 캐리어 맨 위에 두고, 수하물 위탁 전 출국장 세관 확인 및 약 9% 예상 환급액·28일 즉시 환급 가승인 정산을 완료하세요.",
                de: "Versiegelte Tax-Free-Waren oben einpacken, VOR der Gepäckaufgabe beim Zoll prüfen lassen, ca. 9 % Netto-Erstattung prüfen und 28-Tage-Vorautorisierung schließen."
            )
        case .s10LandingFirstHour:
            return LioProactive2Copy(
                en: "Two essentials in your first hour: confirm whether your stay requires 24h police registration (auto for hotels vs free online for homestays) and remember Alipay/WeChat foreign cards are fee-free up to ¥200 per charge.",
                zh: "落地首小时两件大事：① 区分住酒店（自动登记）与住民宿（24h 内免费经 s.nia.gov.cn / 12367 登记）；② 支付宝/微信绑外卡单笔 ≤¥200 免 3% 手续费。",
                fr: "Deux essentiels dès l’arrivée : enregistrement sous 24 h (automatique à l’hôtel, gratuit en ligne chez l’habitant) et 0 % de frais carte étrangère jusqu’à 200 ¥.",
                ja: "到着1時間の重要2点：① ホテルは自動登記・民宿は24時間以内に無料オンライン登記必須；② Alipay/WeChat海外カードは1回200元以下で3%手数料無料。",
                ru: "Два главных правила в первый час: регистрация за 24 ч (в отеле автоматически, в частном жилье бесплатно онлайн) и 0% комиссии по карте до 200 ¥.",
                es: "Dos claves en tu primera hora: registro en 24 h (automático en hotel, gratis online en alojamiento privado) y 0 % de comisión con tarjeta extranjera hasta 200 ¥.",
                ko: "도착 첫 1시간 필수 2가지: ① 호텔 자동 등록 vs 민박 24시간 내 무료 온라인 등록; ② 알리페이·위챗 해외 카드 건당 200위안 이하 3% 수수료 면제.",
                de: "Zwei Essentials in der ersten Stunde: 24-Std.-Meldepflicht (im Hotel automatisch, privat kostenlos online) und 0 % Gebühr bei ausländischen Karten bis 200 ¥."
            )
        }
    }

    public static func primaryCTA(for scenario: LioProactive2ScenarioID) -> LioProactive2Copy {
        switch scenario {
        case .s01FlightDelayMidnight:
            return LioProactive2Copy(
                en: "Copy / Show Chinese hold card",
                zh: "复制 / 亮出中文留房卡",
                fr: "Copier / Afficher la carte",
                ja: "中国語留房カードをコピー・表示",
                ru: "Скопировать / Показать карточку",
                es: "Copiar / Mostrar tarjeta china",
                ko: "중국어 객실 유지 카드 복사·표시",
                de: "Chinesische Karte kopieren / zeigen"
            )
        case .s02WeatherIndoorSwap:
            return LioProactive2Copy(
                en: "Preview indoor swap (TripDiffCard)",
                zh: "一键预览替换（TripDiffCard）",
                fr: "Prévisualiser l’échange intérieur",
                ja: "屋内代替案をプレビュー",
                ru: "Предпросмотр крытой замены",
                es: "Previsualizar cambio interior",
                ko: "실내 일정 교체 미리보기",
                de: "Indoor-Tausch ansehen (TripDiffCard)"
            )
        case .s03TicketDropAlarm15m:
            return LioProactive2Copy(
                en: "Open official booking channel",
                zh: "直达官方购票页",
                fr: "Ouvrir le canal officiel",
                ja: "公式予約ページを開く",
                ru: "Открыть официальный канал",
                es: "Abrir canal oficial",
                ko: "공식 예매 채널 열기",
                de: "Offiziellen Buchungskanal öffnen"
            )
        case .s04CheckoutEveLuggage:
            return LioProactive2Copy(
                en: "Show front-desk SF Express card",
                zh: "亮出前台代叫顺丰沟通卡",
                fr: "Carte réception SF Express",
                ja: "フロント用順豊依頼カード表示",
                ru: "Карточка SF Express для ресепшн",
                es: "Mostrar tarjeta SF Express recepción",
                ko: "프런트 순펑 요청 카드 보기",
                de: "SF-Express-Rezeptionskarte zeigen"
            )
        case .s05Transit240hExit:
            return LioProactive2Copy(
                en: "Verify 4-item exit checklist",
                zh: "核对 4 项离境自检清单",
                fr: "Vérifier la liste de sortie (4 points)",
                ja: "4項目の出国チェックリストを確認",
                ru: "Проверить чек-лист выезда (4 пункта)",
                es: "Revisar lista de salida (4 pasos)",
                ko: "4가지 출국 체크리스트 확인",
                de: "4-Punkte-Ausreise-Checkliste prüfen"
            )
        case .s06HSRBoardingT45:
            return LioProactive2Copy(
                en: "Show manual passport lane card",
                zh: "亮出护照人工通道求助卡",
                fr: "Afficher carte voie manuelle",
                ja: "有人通路ヘルプカードを表示",
                ru: "Карточка ручного прохода по паспорту",
                es: "Mostrar tarjeta carril manual",
                ko: "여권 유인 통로 도움 카드 보기",
                de: "Pass-Schalter-Hilfekarte zeigen"
            )
        case .s07ESIMAndCaptiveOffline:
            return LioProactive2Copy(
                en: "Open Offline Survival Pack",
                zh: "打开加密离线生存包",
                fr: "Ouvrir le pack survie hors ligne",
                ja: "暗号化オフラインパックを開く",
                ru: "Открыть офлайн-пакет выживания",
                es: "Abrir paquete sin conexión",
                ko: "암호화 오프라인 생존 팩 열기",
                de: "Offline-Notfallpaket öffnen"
            )
        case .s08VenueClosureConflict48h:
            return LioProactive2Copy(
                en: "Swap to open trip day",
                zh: "预览互换至行程开放日",
                fr: "Échanger vers un jour ouvert",
                ja: "開館日への振替をプレビュー",
                ru: "Перенести на открытый день",
                es: "Cambiar a un día abierto",
                ko: "개관일로 일정 교환 미리보기",
                de: "Auf offenen Reisetag tauschen"
            )
        case .s09DepartureTaxRefund12h:
            return LioProactive2Copy(
                en: "Show Customs counter direction card",
                zh: "亮出海关退税柜台问路卡",
                fr: "Carte direction comptoir douane",
                ja: "税関免税カウンター案内カード",
                ru: "Карточка поиска стойки таможни",
                es: "Tarjeta para hallar Aduanas Tax-Free",
                ko: "세관 환급 카운터 길찾기 카드",
                de: "Wegweiser-Karte zum Zollschalter"
            )
        case .s10LandingFirstHour:
            return LioProactive2Copy(
                en: "Open ¥200 fee split & registration",
                zh: "打开 ¥200 试算与登记指引",
                fr: "Calculateur 200 ¥ & enregistrement",
                ja: "200元試算と宿泊登記ガイド",
                ru: "Калькулятор 200 ¥ и регистрация",
                es: "Calculadora 200 ¥ y registro 24 h",
                ko: "200위안 수수료 계산 및 숙박 등록",
                de: "200-¥-Rechner & 24-Std.-Meldung"
            )
        }
    }

    public static func platformColorLabel(_ color: LioRailPlatformMarkerColor) -> LioProactive2Copy {
        switch color {
        case .green:
            return LioProactive2Copy(en: "Green marker", zh: "绿色地标", fr: "Repère vert", ja: "緑の乗車位置", ru: "Зелёная разметка", es: "Marca verde", ko: "초록색 표지", de: "Grüne Markierung")
        case .blue:
            return LioProactive2Copy(en: "Blue marker", zh: "蓝色地标", fr: "Repère bleu", ja: "青の乗車位置", ru: "Синяя разметка", es: "Marca azul", ko: "파란색 표지", de: "Blaue Markierung")
        case .yellow:
            return LioProactive2Copy(en: "Yellow marker", zh: "黄色地标", fr: "Repère jaune", ja: "黄の乗車位置", ru: "Жёлтая разметка", es: "Marca amarilla", ko: "노란색 표지", de: "Gelbe Markierung")
        case .purple:
            return LioProactive2Copy(en: "Purple marker", zh: "紫色地标", fr: "Repère violet", ja: "紫の乗車位置", ru: "Фиолетовая разметка", es: "Marca morada", ko: "보라색 표지", de: "Violette Markierung")
        case .orange:
            return LioProactive2Copy(en: "Orange marker", zh: "橙色地标", fr: "Repère orange", ja: "橙の乗車位置", ru: "Оранжевая разметка", es: "Marca naranja", ko: "주황색 표지", de: "Orange Markierung")
        }
    }

    public static let hsrGateClosesShort = LioProactive2Copy(
        en: "Gate closes -5m",
        zh: "发车前5分钟停检",
        fr: "Fermeture -5 min",
        ja: "発車5分前締切",
        ru: "Закрытие -5 мин",
        es: "Cierra -5 min",
        ko: "출발 5분 전 마감",
        de: "Gate zu -5 Min."
    )

    public static let hsrGatePrefix = LioProactive2Copy(
        en: "Gate",
        zh: "检票口",
        fr: "Porte",
        ja: "改札口",
        ru: "Выход",
        es: "Puerta",
        ko: "개찰구",
        de: "Gate"
    )

    public static let s02SampleOutdoorStop = LioProactive2Copy(
        en: "Temple of Heaven Park",
        zh: "天坛公园",
        fr: "Parc du Temple du Ciel",
        ja: "天壇公園",
        ru: "Парк Храма Неба",
        es: "Parque del Templo del Cielo",
        ko: "천단 공원",
        de: "Himmelstempel-Park"
    )

    public static let s02SampleIndoorStop = LioProactive2Copy(
        en: "National Museum of China",
        zh: "中国国家博物馆",
        fr: "Musée national de Chine",
        ja: "中国国家博物館",
        ru: "Национальный музей Китая",
        es: "Museo Nacional de China",
        ko: "중국국가박물관",
        de: "Chinesisches Nationalmuseum"
    )

    public static let s04Checklist: [LioProactive2Copy] = [
        LioProactive2Copy(
            en: "1. Physical passport required (real-name postal rule)",
            zh: "1. 携实体护照实名寄递（法定寄递规范）",
            fr: "1. Passeport physique requis (règle postale nominative)",
            ja: "1. 実物パスポート必須（法定実名発送ルール）",
            ru: "1. Нужен паспорт (правило именной пересылки)",
            es: "1. Pasaporte físico obligatorio (envío nominal)",
            ko: "1. 실물 여권 필수 (실명 택배 발송 규정)",
            de: "1. Physischer Reisepass erforderlich (Klarnamenpflicht)"
        ),
        LioProactive2Copy(
            en: "2. Keep suitcase unlocked for open-box inspection",
            zh: "2. 先不锁死行李箱，方便快递员依法开箱验视",
            fr: "2. Laissez la valise déverrouillée pour le contrôle ouvert",
            ja: "2. 開封検査のためスーツケースを施錠しないでください",
            ru: "2. Не запирайте чемодан до обязательного досмотра",
            es: "2. No cierres la maleta antes de la inspección abierta",
            ko: "2. 개봉 검사를 위해 캐리어를 잠그지 마세요",
            de: "2. Koffer für die Öffnungskontrolle unverschlossen lassen"
        ),
        LioProactive2Copy(
            en: "3. No power banks in air parcels · Zero room numbers",
            zh: "3. 充电宝禁寄航空件 · 严禁写入酒店房号",
            fr: "3. Pas de batterie externe par avion · Zéro numéro de chambre",
            ja: "3. モバイルバッテリー空輸禁止 · 部屋番号記載厳禁",
            ru: "3. Без пауэрбанков авиапочтой · Без номера комнаты",
            es: "3. Sin baterías externas por aire · Nunca el número de habitación",
            ko: "3. 보조배터리 항공 발송 금지 · 객실 번호 기재 금지",
            de: "3. Keine Powerbanks per Luftfracht · Keine Zimmernummern"
        )
    ]

    public static let s05Checklist: [LioProactive2Copy] = [
        LioProactive2Copy(
            en: "1. Physical passport & immigration stamp exit date",
            zh: "1. 实体护照在手，并核对边检印章截止日期",
            fr: "1. Passeport physique et date limite du tampon d’entrée",
            ja: "1. 実物パスポートと入国印の滞在期限日を確認",
            ru: "1. Паспорт при себе и проверка даты в штампе въезда",
            es: "1. Pasaporte físico y fecha límite del sello migratorio",
            ko: "1. 실물 여권 소지 및 입국 도장 만료일 확인",
            de: "1. Physischer Pass & Ausreisedatum auf dem Stempel prüfen"
        ),
        LioProactive2Copy(
            en: "2. Confirmed onward ticket to a third country/region",
            zh: "2. 确认离境前往第三国或地区的联程机票未跨日延误",
            fr: "2. Billet confirmé vers un pays ou une région tiers",
            ja: "2. 第三国・地域への乗継出国便の確定状況を確認",
            ru: "2. Подтверждённый билет в третью страну или регион",
            es: "2. Billete confirmado hacia un tercer país o región",
            ko: "2. 제3국·지역행 연결 출국 항공권 확정 확인",
            de: "2. Bestätigtes Weiterreiseticket in ein Drittland/Gebiet"
        ),
        LioProactive2Copy(
            en: "3. Stayed within permitted port and province zones",
            zh: "3. 确认全程未越过 240h 过境免签允许停留区域边界",
            fr: "3. Séjour respecté dans les provinces et ports autorisés",
            ja: "3. 240時間トランジット許可エリア内の滞在を確認",
            ru: "3. Пребывание строго в разрешённых провинциях и зонах",
            es: "3. Estancia dentro de las provincias y puertos permitidos",
            ko: "3. 240시간 환승 허용 성·출입국항 구역 준수 확인",
            de: "3. Aufenthalt innerhalb der erlaubten Provinzen & Häfen"
        ),
        LioProactive2Copy(
            en: "4. Arrive at the international port >= 3h before departure",
            zh: "4. 建议提前至少 3 小时抵达国际口岸值机与边检",
            fr: "4. Arrivez au port international au moins 3 h avant le départ",
            ja: "4. 国際線出発の3時間以上前に空港・口岸へ到着",
            ru: "4. Прибудьте в международный пункт минимум за 3 ч до вылета",
            es: "4. Llega al puerto internacional al menos 3 h antes de salir",
            ko: "4. 국제선 출발 최소 3시간 전 출국장 도착 권장",
            de: "4. Mindestens 3 Std. vor Abflug am internationalen Terminal sein"
        )
    ]

    public static func s09Checklist(estimatedNetText: String, language: LioLanguage) -> [String] {
        [
            LioProactive2Copy(
                en: "1. Pack checked tax-free items at the top (keep sealed)",
                zh: "1. 拟托运退税商品放在箱顶，保持「一单一包」未拆封",
                fr: "1. Placez les achats détaxés en haut du bagage (scellés)",
                ja: "1. 預け入れ免税品はスーツケース上部へ（未開封のまま）",
                ru: "1. Положите товары Tax-Free сверху чемодана (не вскрывать)",
                es: "1. Coloca los artículos Tax-Free arriba (sin abrir el sello)",
                ko: "1. 위탁 면세품은 캐리어 맨 위에 미개봉 상태로 보관",
                de: "1. Tax-Free-Waren ganz oben verpacken (versiegelt lassen)"
            ).text(language),
            LioProactive2Copy(
                en: "2. Estimated net refund (~9%): \(estimatedNetText) (Customs decides final)",
                zh: "2. 估算净退约 9%：\(estimatedNetText)（最终以海关与窗口为准）",
                fr: "2. Remboursement net estimé (~9 %) : \(estimatedNetText) (douane décisionnaire)",
                ja: "2. 推定実質還付額（約9%）：\(estimatedNetText)（最終額は税関・窓口決定）",
                ru: "2. Оценка чистого возврата (~9%): \(estimatedNetText) (итог решает таможня)",
                es: "2. Reembolso neto estimado (~9 %): \(estimatedNetText) (decisión final de Aduanas)",
                ko: "2. 예상 순 환급액(약 9%): \(estimatedNetText) (최종 금액은 세관·창구 기준)",
                de: "2. Geschätzte Netto-Erstattung (~9 %): \(estimatedNetText) (Zoll entscheidet)"
            ).text(language),
            LioProactive2Copy(
                en: "3. Close any 28-day instant-refund card pre-authorization",
                zh: "3. 若办过「即买即退」，备好担保卡并在 28 天内离境核销",
                fr: "3. Clôturez toute préautorisation de remboursement immédiat sous 28 j",
                ja: "3. 「即買即退」利用時は28日以内に出国消込を完了",
                ru: "3. Закройте преавторизацию мгновенного возврата в срок 28 дней",
                es: "3. Cierra la preautorización de reembolso inmediato en 28 días",
                ko: "3. 즉시 환급 이용 시 28일 이내 출국 정산으로 가승인 해제",
                de: "3. 28-Tage-Vorautorisierung bei Soforterstattung abschließen"
            ).text(language),
            LioProactive2Copy(
                en: "4. Arrive 30–60m early: Landside Customs -> Bag Drop -> Airside Counter",
                zh: "4. 预留 30–60 分钟：先陆侧海关验核盖章 -> 办托运 -> 安检后领款",
                fr: "4. Prévoyez 30–60 min : Douane -> Dépôt bagages -> Guichet après sécurité",
                ja: "4. 30〜60分余裕を：出発ロビー税関 -> 受託手荷物 -> 保安通過後窓口",
                ru: "4. Заложите 30–60 мин: Таможня -> Сдача багажа -> Стойка за досмотром",
                es: "4. Llega 30–60 min antes: Aduanas -> Facturación -> Mostrador tras seguridad",
                ko: "4. 30~60분 여유 확보: 출국장 세관 -> 수하물 위탁 -> 보안검색 후 환급 창구",
                de: "4. 30–60 Min. extra einplanen: Zoll -> Gepäckaufgabe -> Schalter nach Kontrolle"
            ).text(language)
        ]
    }

    public static func s10FeeExampleLine(
        amountText: String,
        feeText: String,
        splitCount: Int,
        language: LioLanguage
    ) -> String {
        LioProactive2Copy(
            en: "¥200 rule example (\(amountText)): 3% single-charge fee = \(feeText); splitting into \(splitCount)x <= ¥200 saves \(feeText)",
            zh: "¥200 规则示例（\(amountText)）：单笔 3% 手续费约 \(feeText)；按需拆为 \(splitCount) 笔 ≤¥200 可省 \(feeText)",
            fr: "Exemple seuil 200 ¥ (\(amountText)) : frais 3 % = \(feeText) ; diviser en \(splitCount) paiements ≤ 200 ¥ économise \(feeText)",
            ja: "200元ルール例（\(amountText)）：1回3%手数料 \(feeText)／200元以下×\(splitCount)回に分けると \(feeText) 節約",
            ru: "Пример правила 200 ¥ (\(amountText)): комиссия 3% = \(feeText); разбиение на \(splitCount) чека ≤ 200 ¥ экономит \(feeText)",
            es: "Ejemplo regla 200 ¥ (\(amountText)): comisión 3 % = \(feeText); dividir en \(splitCount) pagos ≤ 200 ¥ ahorra \(feeText)",
            ko: "200위안 규칙 예시(\(amountText)): 단일 결제 3% 수수료 \(feeText) · 200위안 이하 \(splitCount)회 분할 시 \(feeText) 절약",
            de: "200-¥-Beispiel (\(amountText)): 3 % Einzelgebühr = \(feeText); Aufteilen in \(splitCount)x ≤ 200 ¥ spart \(feeText)"
        ).text(language)
    }
}
