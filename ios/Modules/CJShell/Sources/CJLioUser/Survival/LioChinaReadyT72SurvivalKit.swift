import CJTripClient
import Foundation

/// Field-by-field EN/ZH anti-phishing guide for the National Immigration Administration (NIA) 24h Online Arrival Card.
/// Strictly locks `LioArrivalCard.officialURL` (`s.nia.gov.cn`), explicitly marks the service 100% FREE,
/// and NEVER collects or uploads passport numbers or passenger photos.
struct LioNIAFieldGuideItem: Identifiable, Equatable, Sendable {
    let id: String
    let labelZH: String
    let labelEN: String
    let tip: LioLocalizedSeven
    let requiresLocalOnlySensitiveInput: Bool

    struct LioLocalizedSeven: Equatable, Sendable {
        let en: String
        let zh: String
        let fr: String
        let ja: String
        let ru: String
        let es: String
        let ko: String
        let de: String

        func text(_ l: LioLanguage) -> String {
            l.pick(en: en, zh: zh, fr: fr, ja: ja, ru: ru, es: es, ko: ko, de: de)
        }
    }

    static let all: [LioNIAFieldGuideItem] = [
        LioNIAFieldGuideItem(
            id: "passport",
            labelZH: "护照号码 / 姓名（仅在 s.nia.gov.cn 填写）",
            labelEN: "Passport No. & Surname / Given Name",
            tip: .init(
                en: "Enter directly on the official s.nia.gov.cn page only. Never type your passport number into third-party sites or apps.",
                zh: "仅在 s.nia.gov.cn 官方页面直接输入，切勿在任何第三方代填网站或本应用内填写护照号。",
                fr: "Saisissez uniquement sur le site officiel s.nia.gov.cn. Ne saisissez jamais votre numéro de passeport sur un site tiers.",
                ja: "必ず公式 s.nia.gov.cn ページに直接入力してください。第三者サイトには絶対に入力しないでください。",
                ru: "Вводите только напрямую на официальном сайте s.nia.gov.cn. Не вводите номер паспорта на сторонних сайтах.",
                es: "Introdúcelo únicamente en la página oficial s.nia.gov.cn. Nunca escribas tu pasaporte en sitios de terceros.",
                ko: "반드시 공식 s.nia.gov.cn 페이지에서만 직접 입력하세요. 제3자 사이트에는 절대 입력하지 마세요.",
                de: "Nur direkt auf der offiziellen Seite s.nia.gov.cn eingeben. Gib deine Passnummer niemals auf Drittanbieter-Websites oder in Apps ein."
            ),
            requiresLocalOnlySensitiveInput: true
        ),
        LioNIAFieldGuideItem(
            id: "flight_train",
            labelZH: "入境航班号 / 车次（如 CA982 / MU5102）",
            labelEN: "Inbound Flight / Train / Vessel No.",
            tip: .init(
                en: "Use the operating carrier code and number of the flight landing in Mainland China (not your connecting domestic leg).",
                zh: "填写实际降落中国大陆口岸的入境航班号（不含中转前的国内衔接段）。",
                fr: "Indiquez le numéro du vol qui atterrit en Chine continentale.",
                ja: "中国本土に到着する国際線の便名を入力します。",
                ru: "Укажите номер рейса, которым вы прилетаете в материковый Китай.",
                es: "Usa el número del vuelo que aterriza en China continental.",
                ko: "중국 본토에 도착하는 입국 항공편 번호를 입력하세요.",
                de: "Gib die Flugnummer des Fluges an, der direkt auf dem chinesischen Festland landet (nicht den innerstaatlichen Anschlussflug)."
            ),
            requiresLocalOnlySensitiveInput: false
        ),
        LioNIAFieldGuideItem(
            id: "purpose",
            labelZH: "入境事由（旅游 Tourism / 商务 Business / 过境 Transit）",
            labelEN: "Purpose of Visit",
            tip: .init(
                en: "Select Sightseeing/Leisure for holidays, Business for meetings, or Transit when entering under the 240h transit visa-free policy.",
                zh: "观光选旅游（Sightseeing/Tourism），出差选商务（Business），240 小时过境免签选过境（Transit）。",
                fr: "Choisissez Tourisme, Affaires ou Transit (pour le transit sans visa de 240 h).",
                ja: "観光はTourism、出張はBusiness、240時間トランジット免除はTransitを選びます。",
                ru: "Выберите Туризм, Бизнес или Транзит (для 240-часового безвизового транзита).",
                es: "Elige Turismo, Negocios o Tránsito (para el tránsito sin visado de 240 h).",
                ko: "관광은 Tourism, 출장은 Business, 240시간 환승 무비자는 Transit를 선택하세요.",
                de: "Wähle Tourismus für Urlaub, Geschäftlich für Termine oder Transit bei Einreise unter der 240-Std.-Transitregelung."
            ),
            requiresLocalOnlySensitiveInput: false
        ),
        LioNIAFieldGuideItem(
            id: "hotel_address",
            labelZH: "在华住址（首晚酒店中文名与完整地址）",
            labelEN: "Address in China (First-Night Hotel)",
            tip: .init(
                en: "Copy your first-night hotel name & address below (room number is NOT needed and never included).",
                zh: "直接复制下方首晚酒店中文名称与地址即可（无需也不应填写房间号）。",
                fr: "Copiez ci-dessous le nom et l'adresse de votre premier hôtel (sans numéro de chambre).",
                ja: "下の初泊ホテル名・住所をコピーして貼り付けてください（部屋番号は不要です）。",
                ru: "Скопируйте название и адрес первого отеля ниже (номер комнаты не нужен).",
                es: "Copia abajo el nombre y dirección de tu primer hotel (no hace falta el número de habitación).",
                ko: "아래 첫날 호텔 이름과 주소를 복사해 붙여 넣으세요(객실 번호 불필요).",
                de: "Kopiere unten Namen und Adresse deines Hotels für die erste Nacht (Zimmernummer ist nicht erforderlich)."
            ),
            requiresLocalOnlySensitiveInput: false
        ),
        LioNIAFieldGuideItem(
            id: "onward_transit",
            labelZH: "离境前往国家/地区与联程机票（240 小时过境必填）",
            labelEN: "Onward Third Country/Region & Confirmed Ticket",
            tip: .init(
                en: "Required for 240h transit visa-free: must be a DIFFERENT country/region from your inbound origin (HK/MO/TW qualify).",
                zh: "240 小时过境免签必填：离境目的地必须与来华出发地不同（香港/澳门/台湾属于合规第三地区）。",
                fr: "Obligatoire pour le transit 240 h : destination différente du pays de départ (HK/MO/TW acceptés).",
                ja: "240時間トランジット免除では必須：出発地と異なる第三国・地域（香港・マカオ・台湾可）の確定航空券が必要です。",
                ru: "Обязательно для транзита 240 ч: пункт назначения должен отличаться от страны вылета (Гонконг/Макао/Тайвань подходят).",
                es: "Obligatorio para tránsito 240 h: destino distinto al país de origen (HK/MO/TW válidos).",
                ko: "240시간 환승 무비자 필수: 출발지와 다른 제3국/지역(홍콩·마카오·대만 가능) 확정 항공권이 필요합니다.",
                de: "Pflicht für 240-Std.-Transit: Weiterreiseziel muss sich vom Abflugland unterscheiden (Hongkong/Macau/Taiwan gelten als Drittregion)."
            ),
            requiresLocalOnlySensitiveInput: false
        ),
    ]
}

/// Pure helper enforcing strict anti-phishing & zero-PII guarantees for the T-72h Survival Pack.
enum LioChinaReadyT72Rules {
    static let officialNIADomain = "s.nia.gov.cn"
    static let collectsPassportNumberInApp = false

    /// Validates that only the hardcoded official NIA HTTPS URL is ever launched.
    static var verifiedOfficialNIAURL: URL? {
        LioArrivalCard.isOfficial(LioArrivalCard.officialURL) ? LioArrivalCard.officialURL : nil
    }

    /// Sanitizes an optional hotel name & address so room numbers, passports, IDs, phones, emails,
    /// fullwidth/zero-width obfuscations, or Chinese floor/room expressions can never be copied/leaked.
    /// Fails closed to `nil` if any non-empty input field contains forbidden PII or fails public sanitization.
    static func safeHotelAddressCopyString(nameZH: String?, addressZH: String?) -> String? {
        let rawName = nameZH?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let rawAddr = addressZH?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        if !rawName.isEmpty {
            guard !LioStrictPIIScanner.containsForbiddenPII(rawName),
                  LioTripPublicShowCardSanitizer.sanitizePublicText(rawName) != nil else {
                return nil
            }
        }
        if !rawAddr.isEmpty {
            guard !LioStrictPIIScanner.containsForbiddenPII(rawAddr),
                  LioTripPublicShowCardSanitizer.sanitizePublicText(rawAddr) != nil else {
                return nil
            }
        }
        let safeName = LioTripPublicShowCardSanitizer.sanitizePublicText(rawName)
        let safeAddr = LioTripPublicShowCardSanitizer.sanitizePublicText(rawAddr)
        let parts = [safeName, safeAddr].compactMap { $0 }.filter { !$0.isEmpty }
        guard !parts.isEmpty else { return nil }
        let joined = parts.joined(separator: " · ")
        guard !LioStrictPIIScanner.containsForbiddenPII(joined) else {
            return nil
        }
        return joined
    }
}

/// Live 1.8s bounded HTTP probe for China airport/hotel Wi-Fi captive portal detection.
/// Uses an ephemeral session with redirect interception so 302 login portals fail-fast into Offline Survival Mode.
enum LioCaptivePortalLiveProbe {
    static let defaultProbeURL = URL(string: "https://go2china.space/healthz")!

    private final class NoRedirectDelegate: NSObject, URLSessionTaskDelegate, Sendable {
        func urlSession(
            _ session: URLSession,
            task: URLSessionTask,
            willPerformHTTPRedirection response: HTTPURLResponse,
            newRequest request: URLRequest,
            completionHandler: @escaping (URLRequest?) -> Void
        ) {
            // Stop immediately on 3xx redirects so captive portals are classified deterministically.
            completionHandler(nil)
        }
    }

    static func probe(url: URL = defaultProbeURL) async -> LioConnectivityProbeOutcome {
        let config = URLSessionConfiguration.ephemeral
        config.waitsForConnectivity = false
        config.timeoutIntervalForRequest = LioCaptivePortalBreaker.timeoutSeconds
        config.timeoutIntervalForResource = LioCaptivePortalBreaker.timeoutSeconds
        config.requestCachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        let delegate = NoRedirectDelegate()
        let session = URLSession(configuration: config, delegate: delegate, delegateQueue: nil)
        defer { session.invalidateAndCancel() }

        var request = URLRequest(url: url)
        request.httpMethod = "GET"
        request.timeoutInterval = LioCaptivePortalBreaker.timeoutSeconds
        request.setValue("no-cache", forHTTPHeaderField: "Cache-Control")

        let started = Date()
        do {
            let (data, response) = try await session.data(for: request)
            let elapsed = Date().timeIntervalSince(started)
            guard let http = response as? HTTPURLResponse else {
                return .transportFailure
            }
            return LioCaptivePortalBreaker.classifyHTTPResponse(
                statusCode: http.statusCode,
                contentType: http.value(forHTTPHeaderField: "Content-Type"),
                body: data,
                latencySeconds: elapsed
            )
        } catch {
            return .transportFailure
        }
    }
}

/// Complete 8-language copy for T-72h China Customs Battle Pack + Landing Pulse Check + Offline Prep.
enum LioChinaReadyT72Copy {
    static func title(_ l: LioLanguage) -> String {
        l.pick(
            en: "T-72h China Entry & Landing Kit",
            zh: "T-72h 中国通关作战包",
            fr: "Kit arrivée Chine T-72 h",
            ja: "出発72時間前 中国入国サバイバルパック",
            ru: "Набор въезда в Китай (за 72 ч)",
            es: "Kit de entrada a China T-72 h",
            ko: "출발 72시간 전 중국 입국 생존 키트",
            de: "T-72h Einreise- & Landungspaket China"
        )
    }

    static func transitSectionTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "240h Transit Visa-Free Route Check (A → China → B)",
            zh: "240 小时过境免签路线校验（防 A→中国→A 拒载）",
            fr: "Vérification transit sans visa 240 h (A → Chine → B)",
            ja: "240時間トランジットビザ免除 経路チェック（A→中国→B）",
            ru: "Проверка 240-часового транзита (A → Китай → B)",
            es: "Verificador de tránsito sin visado 240 h (A → China → B)",
            ko: "240시간 환승 무비자 노선 검증 (A→중국→B)",
            de: "240-Std.-Transit-Routenprüfung (A → China → B)"
        )
    }

    static func originLabel(_ l: LioLanguage) -> String {
        l.pick(en: "Flying FROM (Origin)", zh: "来华出发地（A）", fr: "Départ DE (A)", ja: "出発地（A）", ru: "Вылет ИЗ (A)", es: "Origen (A)", ko: "출발 국가/지역 (A)", de: "Abflug AUS (A)")
    }

    static func nextLabel(_ l: LioLanguage) -> String {
        l.pick(en: "Flying ONWARD TO (B)", zh: "离境前往地（B）", fr: "Destination SUIVANTE (B)", ja: "次の目的地（B）", ru: "Вылет В (B)", es: "Destino siguiente (B)", ko: "다음 목적지 (B)", de: "Weiterflug NACH (B)")
    }

    static func transitVerdictHeadline(_ eval: Transit240hRouteEvaluation, _ l: LioLanguage) -> String {
        switch eval.verdict {
        case .validThirdRegion:
            if eval.usesHKMOTWThirdRegion {
                return l.pick(
                    en: "Valid A → China → B pattern (HK / Macao / Taiwan counts as a third region)",
                    zh: "符合 A → 中国 → B 过境结构（香港/澳门/台湾属于合规第三地区）",
                    fr: "Trajet A → Chine → B conforme (HK / Macao / Taïwan compte comme région tierce)",
                    ja: "A → 中国 → B の第三国・地域条件に合致（香港・マカオ・台湾は有効）",
                    ru: "Маршрут A → Китай → B подходит (Гонконг/Макао/Тайвань — третья сторона)",
                    es: "Ruta A → China → B válida (HK / Macao / Taiwán cuenta como tercera región)",
                    ko: "A → 중국 → B 조건 충족 (홍콩·마카오·대만은 제3지역으로 인정)",
                    de: "Gültiges Muster A → China → B (Hongkong / Macau / Taiwan gilt als Drittregion)"
                )
            }
            return l.pick(
                en: "Valid A → China → B third-country transit pattern",
                zh: "符合 A → 中国 → B 第三国过境免签路线要求",
                fr: "Trajet A → Chine → B vers un pays tiers valide",
                ja: "A → 中国 → B の第三国トランジット条件に合致",
                ru: "Маршрут A → Китай → B соответствует условию третьей страны",
                es: "Patrón de tránsito a tercer país A → China → B válido",
                ko: "A → 중국 → B 제3국 환승 조건 충족",
                de: "Gültiges Drittland-Transitmuster A → China → B"
            )
        case .blockedSameOriginReturn:
            return l.pick(
                en: "BOARDING DENIAL RISK: A → China → A round trip does NOT qualify for 240h transit visa-free",
                zh: "高危防拒载预警：A → 中国 → A 同国往返不符合 240 小时过境免签！",
                fr: "RISQUE DE REFUS D'EMBARQUEMENT : un aller-retour A → Chine → A n'est PAS éligible au transit 240 h",
                ja: "搭乗拒否リスク：A → 中国 → A の同一国往復は240時間トランジット免除の対象外です",
                ru: "РИСК ОТКАЗА В ПОСАДКЕ: маршрут A → Китай → A туда-обратно НЕ подходит для 240-часового транзита",
                es: "RIESGO DE DENEGACIÓN DE EMBARQUE: ida y vuelta A → China → A NO califica para tránsito 240 h",
                ko: "탑승 거부 위험: A → 중국 → A 동일 국가 왕복은 240시간 환승 무비자 대상이 아닙니다",
                de: "RISIKO DER BEFÖRDERUNGSVERWEIGERUNG: Hin- und Rückflug A → China → A erfüllt den 240-Std.-Transit NICHT"
            )
        case .invalidMainlandEndpoint:
            return l.pick(
                en: "Both origin and onward destination must be outside Mainland China",
                zh: "出发地和离境目的地均须为中国大陆以外的国家或地区（港澳台可作为第三地区）",
                fr: "Le départ et la destination doivent être hors de Chine continentale",
                ja: "出発地と次の目的地はどちらも中国本土外である必要があります",
                ru: "Пункты вылета и прилёта должны быть за пределами материкового Китая",
                es: "Origen y destino deben estar fuera de China continental",
                ko: "출발지와 다음 목적지는 모두 중국 본토 외 국가·지역이어야 합니다",
                de: "Abflugort und Weiterreiseziel müssen außerhalb Festlandchinas liegen"
            )
        case .incomplete:
            return l.pick(
                en: "Enter both inbound origin (A) and onward destination (B) to verify",
                zh: "填写来华出发地（A）与离境目的地（B）即可自动校验",
                fr: "Saisissez le pays de départ (A) et la destination suivante (B)",
                ja: "出発地（A）と次の目的地（B）を入力して確認してください",
                ru: "Укажите страну вылета (A) и следующий пункт назначения (B)",
                es: "Introduce el origen (A) y el destino siguiente (B) para verificar",
                ko: "출발지(A)와 다음 목적지(B)를 모두 입력해 확인하세요",
                de: "Gib sowohl Abflugland (A) als auch Weiterreiseziel (B) zum Prüfen ein"
            )
        }
    }

    static func niaSectionTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "NIA 24h Online Arrival Card Anti-Phishing Helper",
            zh: "NIA 24 小时在线入境卡逐栏对照防假站助手",
            fr: "Assistant officiel carte d'arrivée NIA 24 h (anti-hameçonnage)",
            ja: "NIA 24時間オンライン入国カード 偽サイト防止ガイド",
            ru: "Помощник по онлайн-карте прибытия NIA 24 ч (защита от фишинга)",
            es: "Asistente oficial tarjeta de llegada NIA 24 h (antifraude)",
            ko: "NIA 24시간 온라인 입국신고서 피싱 방지 도우미",
            de: "NIA-24h-Online-Einreisekarte · Phishing-Schutz"
        )
    }

    static func niaAntiPhishingWarning(_ l: LioLanguage) -> String {
        l.pick(
            en: "100% FREE on the ONLY official domain: s.nia.gov.cn. Any site asking for payment is fake. Go2China NEVER collects or uploads your passport number.",
            zh: "唯一官方免费域名：s.nia.gov.cn（任何收费代填网页均为假站）。Go2China 绝不收集或上传您的护照号码。",
            fr: "100 % GRATUIT sur l'unique domaine officiel : s.nia.gov.cn. Tout site payant est frauduleux. Go2China ne collecte jamais votre numéro de passeport.",
            ja: "唯一の公式無料ドメインは s.nia.gov.cn です。料金を請求するサイトは偽サイトです。Go2Chinaがパスポート番号を収集・送信することはありません。",
            ru: "100% БЕСПЛАТНО только на официальном домене s.nia.gov.cn. Платные сайты — мошенники. Go2China никогда не собирает и не отправляет номер паспорта.",
            es: "100 % GRATIS solo en el dominio oficial s.nia.gov.cn. Cualquier sitio de pago es falso. Go2China nunca recopila ni sube tu número de pasaporte.",
            ko: "유일한 공식 무료 도메인은 s.nia.gov.cn 입니다. 수수료를 요구하는 사이트는 사기입니다. Go2China는 여권 번호를 절대 수집하거나 전송하지 않습니다.",
            de: "100 % KOSTENLOS nur unter der einzigen offiziellen Domain s.nia.gov.cn. Jede kostenpflichtige Seite ist gefälscht. Go2China erfasst oder überträgt niemals deine Passnummer."
        )
    }

    static func openOfficialNIA(_ l: LioLanguage) -> String {
        l.pick(
            en: "Open Official s.nia.gov.cn (Free)",
            zh: "直达官方 s.nia.gov.cn（免费）",
            fr: "Ouvrir s.nia.gov.cn officiel (Gratuit)",
            ja: "公式 s.nia.gov.cn を開く（無料）",
            ru: "Открыть официальный s.nia.gov.cn (Бесплатно)",
            es: "Abrir s.nia.gov.cn oficial (Gratis)",
            ko: "공식 s.nia.gov.cn 열기 (무료)",
            de: "Offizielle Seite s.nia.gov.cn öffnen (Kostenlos)"
        )
    }

    static func landingPulseTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Landing Pulse Check & 1.8s Fake-Online Breaker",
            zh: "落地首测仪与 1.8 秒假联网熔断器",
            fr: "Test réseau à l'arrivée & coupure Wi-Fi captif 1,8 s",
            ja: "到着回線チェック & 1.8秒 偽オンライン遮断",
            ru: "Проверка связи по прилёте и защита 1,8 с от ложного Wi-Fi",
            es: "Prueba al aterrizar y corte de Wi-Fi cautivo en 1,8 s",
            ko: "도착 네트워크 점검 및 1.8초 가짜 온라인 차단기",
            de: "Landungs-Netzcheck & 1,8-s-Schutz vor Schein-WLAN"
        )
    }

    static func landingSteps(_ l: LioLanguage) -> [String] {
        [
            l.pick(
                en: "1. Turn ON Travel eSIM line and enable Data Roaming ON (disable roaming on home SIM).",
                zh: "1. 开启旅行 eSIM 线路并打开「数据漫游」（关闭主卡漫游以防扣费）。",
                fr: "1. Activez l'eSIM de voyage et l'itinérance des données (coupez l'itinérance de la SIM principale).",
                ja: "1. 旅行用eSIMをオンにし「データローミング」を有効化（主回線のローミングはオフ）。",
                ru: "1. Включите туристическую eSIM и «Роуминг данных» (отключите роуминг на домашней SIM).",
                es: "1. Activa la eSIM de viaje y la itinerancia de datos (desactiva el roaming en tu SIM habitual).",
                ko: "1. 여행용 eSIM을 켜고 '데이터 로밍'을 활성화하세요(기존 유심 로밍은 끄기).",
                de: "1. Aktiviere deine Reise-eSIM samt Datenroaming (deaktiviere Roaming auf deiner Heim-SIM)."
            ),
            l.pick(
                en: "2. If airport Wi-Fi stalls >1.8s or pops a +86 login portal, Go2China auto-switches to Offline Survival Mode.",
                zh: "2. 机场 Wi-Fi 若超 1.8 秒无响应或弹出 +86 认证门户，系统自动熔断并切入离线生存模式。",
                fr: "2. Si le Wi-Fi bloque >1,8 s ou demande un SMS +86, Go2China bascule en mode survie hors ligne.",
                ja: "2. 空港Wi-Fiが1.8秒超で応答しない・+86認証が出る場合、自動でオフライン生存モードへ切替。",
                ru: "2. Если Wi-Fi в аэропорту зависает >1,8 с или требует SMS +86, сработает офлайн-режим выживания.",
                es: "2. Si el Wi-Fi tarda >1,8 s o pide SMS +86, Go2China activa el modo supervivencia sin conexión.",
                ko: "2. 공항 Wi-Fi가 1.8초 이상 지연되거나 +86 인증을 요구하면 자동으로 오프라인 생존 모드로 전환됩니다.",
                de: "2. Blockiert das Flughafen-WLAN >1,8 s oder verlangt eine +86-Anmeldung, wechselt Go2China automatisch in den Offline-Modus."
            ),
            l.pick(
                en: "3. Try a ¥2 water/vending machine payment test at arrivals before heading to metro or taxi.",
                zh: "3. 出关后建议先在到达厅自动售货机/便利店花 ¥2 买瓶水完成首笔外卡支付实测。",
                fr: "3. Testez votre carte étrangère avec un achat de ¥2 (eau/distributeur) avant le métro ou le taxi.",
                ja: "3. 地下鉄やタクシーの前に、到着ロビーの売店や自販機で¥2程度の水を買って決済テストをしましょう。",
                ru: "3. Перед метро или такси сделайте тестовую покупку воды за ¥2 в автомате, чтобы проверить оплату.",
                es: "3. Haz una compra de prueba de ¥2 (agua/máquina) al llegar antes de tomar metro o taxi.",
                ko: "3. 지하철이나 택시 타기 전 공항 편의점·자판기에서 ¥2 생수로 첫 결제 테스트를 해보세요.",
                de: "3. Teste deine Zahlungs-App direkt nach der Ankunft mit einem ¥2-Wasser am Automaten, bevor du zu U-Bahn oder Taxi gehst."
            ),
        ]
    }

    static func offlinePrepTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Offline Language Pack & Encrypted Credential Mirror",
            zh: "iOS 26 离线语言包预缓与端侧加密凭证镜像",
            fr: "Pack de langue hors ligne & coffre-fort chiffré local",
            ja: "iOS 26 オフライン言語パック事前準備 & 端末暗号化ミラー",
            ru: "Офлайн-пакет языков и зашифрованная локальная копия билетов",
            es: "Idiomas sin conexión y copia cifrada local de credenciales",
            ko: "iOS 26 오프라인 언어팩 사전 준비 및 암호화 로컬 보관함",
            de: "Offline-Sprachpaket & verschlüsselter Nachweis-Tresor"
        )
    }

    static func languagePackInstalled(_ l: LioLanguage) -> String {
        l.pick(
            en: "On-device Chinese offline translation pack is installed and ready.",
            zh: "本机中文离线翻译语言包已就绪，无网也可本地翻译。",
            fr: "Le pack de traduction hors ligne chinois est installé et prêt.",
            ja: "中国語オフライン翻訳パックはインストール済みです。",
            ru: "Офлайн-пакет перевода для китайского установлен и готов.",
            es: "El paquete sin conexión de chino está instalado y listo.",
            ko: "중국어 오프라인 번역 언어팩이 설치되어 준비되었습니다.",
            de: "Das lokale Offline-Übersetzungspaket für Chinesisch ist installiert und bereit."
        )
    }

    static func downloadLanguagePackCTA(_ l: LioLanguage) -> String {
        l.pick(
            en: "Download Offline Translation Pack",
            zh: "一键预下载离线翻译语言包",
            fr: "Télécharger le pack hors ligne",
            ja: "オフライン言語パックをダウンロード",
            ru: "Скачать офлайн-пакет перевода",
            es: "Descargar paquete sin conexión",
            ko: "오프라인 번역 언어팩 다운로드",
            de: "Offline-Übersetzungspaket herunterladen"
        )
    }

    static func mirrorCredentialsCTA(_ l: LioLanguage) -> String {
        l.pick(
            en: "Seal Encrypted Offline Mirror (AES-GCM)",
            zh: "生成端侧加密离线凭证镜像（AES-GCM）",
            fr: "Créer une copie locale chiffrée (AES-GCM)",
            ja: "端末内暗号化オフラインミラーを作成（AES-GCM）",
            ru: "Сохранить зашифрованную копию (AES-GCM)",
            es: "Crear copia cifrada sin conexión (AES-GCM)",
            ko: "암호화 오프라인 보관함 생성 (AES-GCM)",
            de: "Verschlüsselten Offline-Spiegel sichern (AES-GCM)"
        )
    }

    static func clearMirrorCTA(_ l: LioLanguage) -> String {
        l.pick(
            en: "Erase Local Mirror",
            zh: "清除本地加密镜像",
            fr: "Effacer la copie locale",
            ja: "ローカルミラーを消去",
            ru: "Удалить локальную копию",
            es: "Borrar copia local",
            ko: "로컬 보관함 삭제",
            de: "Lokalen Spiegel löschen"
        )
    }

    private static func russianRecords(_ count: Int) -> String {
        switch LioPluralCategory.integer(count, for: .russian) {
        case .one: "\(count) запись"
        case .few: "\(count) записи"
        default: "\(count) записей"
        }
    }

    static func mirrorSavedStatus(count: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Encrypted mirror sealed (\(count) non-PII \(count == 1 ? "item" : "items") · Keychain AES-256-GCM · zero plaintext on disk)."
        case .chinese: "端侧加密镜像已封存（\(count) 项脱敏凭证 · Keychain AES-256-GCM · 零明文落盘）。"
        case .french: "Coffre local chiffré (\(count) \(count <= 1 ? "élément" : "éléments") sans PII · Keychain AES-256-GCM · zéro texte en clair)."
        case .japanese: "暗号化ミラー保存済み（\(count)件・PII除外・Keychain AES-256-GCM・平文保存なし）。"
        case .russian: "Зашифрованная копия сохранена (\(russianRecords(count)) без PII · Keychain AES-256-GCM)."
        case .spanish: "Copia cifrada guardada (\(count) \(count == 1 ? "elemento" : "elementos") sin PII · Keychain AES-256-GCM · sin texto plano)."
        case .korean: "암호화 보관함 저장 완료 (\(count)건 비식별 항목 · Keychain AES-256-GCM · 평문 저장 없음)."
        case .german: "Verschlüsselter Spiegel gesichert (\(count) \(count == 1 ? "Eintrag" : "Einträge") ohne PII · Keychain AES-256-GCM · kein Klartext)."
        }
    }

    static func copyHotelAddressCTA(_ l: LioLanguage) -> String {
        l.pick(en: "Copy Hotel Address", zh: "复制酒店地址", fr: "Copier l'adresse", ja: "ホテル住所をコピー", ru: "Копировать адрес", es: "Copiar dirección", ko: "호텔 주소 복사", de: "Hoteladresse kopieren")
    }

    static func copiedBadge(_ l: LioLanguage) -> String {
        l.pick(en: "Copied", zh: "已复制", fr: "Copié", ja: "コピー済み", ru: "Скопировано", es: "Copiado", ko: "복사됨", de: "Kopiert")
    }

    static func mirrorSignInRequired(_ l: LioLanguage) -> String {
        l.pick(
            en: "Sign in to your account to seal an account-isolated encrypted offline mirror (guest mode never writes credentials to disk).",
            zh: "请先登录账号后再封存端侧加密离线凭证镜像（访客态严禁向磁盘持久化凭证）。",
            fr: "Connectez-vous pour créer une copie locale chiffrée isolée par compte (le mode invité n'écrit rien sur le disque).",
            ja: "アカウント別の暗号化オフラインミラーを保存するにはサインインしてください（ゲスト状態では保存されません）。",
            ru: "Войдите в аккаунт для создания зашифрованной локальной копии (в гостевом режиме запись на диск запрещена).",
            es: "Inicia sesión para crear una copia cifrada aislada por cuenta (el modo invitado nunca guarda credenciales en disco).",
            ko: "계정별로 격리된 암호화 오프라인 보관함을 저장하려면 로그인하세요(게스트 모드에서는 디스크에 저장하지 않습니다).",
            de: "Melde dich an, um einen kontogetrennten verschlüsselten Offline-Spiegel zu speichern (im Gastmodus wird nichts lokal gespeichert)."
        )
    }

    static func mirrorErrorMessage(_ error: Error, _ l: LioLanguage) -> String {
        if let vaultError = error as? LioEncryptedVaultError {
            switch vaultError {
            case .forbiddenPIIDetected:
                return l.pick(
                    en: "Blocked: sensitive personal information (passport, phone, ID, email, or room number) was detected and cannot be stored in the offline mirror.",
                    zh: "已拦截：检测到敏感个人信息（护照号、手机号、身份证、邮箱或房号），严禁写入离线镜像。",
                    fr: "Bloqué : données sensibles détectées (passeport, téléphone, pièce d'identité, e-mail ou chambre).",
                    ja: "ブロック：個人情報（パスポート・電話番号・ID・メール・部屋番号）が含まれるため保存できません。",
                    ru: "Заблокировано: обнаружены персональные данные (паспорт, телефон, email или номер комнаты).",
                    es: "Bloqueado: se detectaron datos sensibles (pasaporte, teléfono, ID, correo o habitación).",
                    ko: "차단됨: 민감한 개인정보(여권, 전화번호, 신분증, 이메일, 객실 번호)가 감지되어 저장할 수 없습니다.",
                    de: "Blockiert: Sensible persönliche Daten (Pass, Telefon, Ausweis, E-Mail oder Zimmernummer) wurden erkannt und werden nicht gespeichert."
                )
            case .invalidAccountScope:
                return mirrorSignInRequired(l)
            case .backupExclusionFailed, .keychainStatus, .keyUnavailable, .oversizedPayload, .corruptOrTamperedCiphertext:
                break
            }
        }
        return l.pick(
            en: "Could not seal encrypted offline mirror securely (Keychain or backup-exclusion protection unavailable). Nothing was written in plaintext.",
            zh: "无法安全封存端侧加密镜像（Keychain 或防备份保护不可用），未写入任何明文数据。",
            fr: "Impossible de sceller le coffre chiffré (Keychain ou exclusion de sauvegarde indisponible). Aucun texte en clair écrit.",
            ja: "暗号化オフラインミラーを安全に保存できませんでした（Keychainまたはバックアップ除外設定エラー）。平文は書き込まれていません。",
            ru: "Не удалось безопасно сохранить зашифрованную копию (ошибка Keychain или исключения из резервной копии). Открытый текст не записан.",
            es: "No se pudo guardar la copia cifrada (error de Keychain o exclusión de respaldo). No se escribió texto plano.",
            ko: "암호화 오프라인 보관함을 안전하게 저장할 수 없습니다(키체인 또는 백업 제외 보호 오류). 평문은 저장되지 않았습니다.",
            de: "Der verschlüsselte Offline-Spiegel konnte nicht sicher gespeichert werden (Keychain oder Backup-Ausschluss nicht verfügbar). Es wurde kein Klartext geschrieben."
        )
    }
}

#if os(iOS)
import SwiftUI
#if canImport(Translation)
import Translation
#endif
import UIKit

/// T-72h China Entry & Landing Survival Kit view combining:
/// 1. 240h Transit Visa-Free `A -> China -> A` deterministic route validator
/// 2. NIA 24h Online Arrival Card EN/ZH anti-phishing field assistant (`s.nia.gov.cn` locked, zero passport input)
/// 3. Landing Pulse Check + 1.8s Fake-Online Captive Portal Circuit Breaker
/// 4. 1-tap iOS 26 Offline Language Pack Pre-cache & AES-GCM Encrypted Local Credential Mirror
struct LioChinaReadyT72SurvivalView: View {
    let language: LioLanguage
    var hotelNameZH: String? = nil
    var hotelAddressZH: String? = nil
    /// Explicit signed-in account scope; if `nil`, derives from `@Environment(\.lioRoadbookDirectory)`.
    /// When signed out (no account scope), sealing to disk stays strictly disabled (zero shared `"local-device"` slot).
    var accountScope: String? = nil

    @Environment(\.lioTravelWalletSnapshot) private var walletSnapshot
    @Environment(\.lioRoadbookDirectory) private var roadbookDirectory
    @Environment(\.openURL) private var openURL

    @State private var originRegion = "US"
    @State private var nextRegion = "HK"
    @State private var isProbing = false
    @State private var translationStatus: LioLocalTranslationAvailability = .unavailable
    @State private var mirroredCount: Int? = nil
    @State private var mirrorErrorText: String? = nil
    @State private var copiedHotel = false
    @State private var prepareLanguageTrigger = 0

    private var network: LioNetworkStatus { LioNetworkStatus.shared }

    private var transitEvaluation: Transit240hRouteEvaluation {
        Transit240hRouteValidator.evaluate(origin: originRegion, next: nextRegion)
    }

    private var targetTranslationLanguage: LioTranslationLanguage {
        let app = LioTranslationLanguage(appLanguage: language)
        return app == .chinese ? .english : app
    }

    private var safeHotelCopy: String? {
        LioChinaReadyT72Rules.safeHotelAddressCopyString(nameZH: hotelNameZH, addressZH: hotelAddressZH)
    }

    private var resolvedAccountScope: String? {
        if let explicit = accountScope?.trimmingCharacters(in: .whitespacesAndNewlines), !explicit.isEmpty {
            return explicit
        }
        if let dir = roadbookDirectory {
            return "acct-dir:\(dir.standardizedFileURL.path)"
        }
        return nil
    }

    private var vault: LioEncryptedOfflineVault? {
        guard let scope = resolvedAccountScope else { return nil }
        return LioEncryptedOfflineVault(
            directory: LioEncryptedOfflineVault.defaultDirectory(),
            accountScope: scope,
            keyStore: LioKeychainVaultKeyStore()
        )
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                landingPulseCard
                transit240hCard
                niaAntiPhishingCard
                offlinePrepCard
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioChinaReadyT72Copy.title(language))
        .navigationBarTitleDisplayMode(.inline)
        .task(id: resolvedAccountScope) {
            translationStatus = await LioSystemTranslator.availability(from: .chinese, to: targetTranslationLanguage)
            if let vault, let existing = try? await vault.load() {
                mirroredCount = existing.totalCredentialCount
            } else {
                mirroredCount = nil
            }
        }
        .modifier(LioOfflineLanguagePrepareModifier(
            trigger: prepareLanguageTrigger,
            target: targetTranslationLanguage,
            onCompleted: {
                Task {
                    translationStatus = await LioSystemTranslator.availability(from: .chinese, to: targetTranslationLanguage)
                }
            }
        ))
    }

    // MARK: - 1. Landing Pulse Check & 1.8s Captive Portal Breaker

    private var landingPulseCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioChinaReadyT72Copy.landingPulseTitle(language), systemImage: network.isOfflineSurvivalActive ? "wifi.exclamationmark" : "bolt.horizontal.circle")
                .font(.headline)
                .foregroundStyle(network.isOfflineSurvivalActive ? LioTheme.vermilion : LioTheme.jade)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)

            Text(LioCaptivePortalCopy.bannerTitle(network.connectivityState, language))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(LioTheme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("lio.t72.connectivity.status")

            if network.isOfflineSurvivalActive {
                Text(LioCaptivePortalCopy.captiveTip(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Button {
                guard !isProbing else { return }
                isProbing = true
                Task {
                    _ = await network.probeCaptivePortal(force: true) {
                        await LioCaptivePortalLiveProbe.probe()
                    }
                    isProbing = false
                }
            } label: {
                HStack(spacing: LioTheme.Spacing.xs) {
                    if isProbing {
                        ProgressView().controlSize(.small)
                    } else {
                        Image(systemName: "waveform.path.ecg")
                    }
                    Text(LioCaptivePortalCopy.recheckButton(language))
                }
                .frame(maxWidth: .infinity, minHeight: 44)
            }
            .buttonStyle(LioPrimaryButtonStyle())
            .disabled(isProbing)
            .accessibilityIdentifier("lio.t72.pulse-check")

            VStack(alignment: .leading, spacing: 4) {
                ForEach(Array(LioChinaReadyT72Copy.landingSteps(language).enumerated()), id: \.offset) { _, step in
                    Text(step)
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    // MARK: - 2. 240h Transit Visa-Free A -> China -> B Validator

    private var transit240hCard: some View {
        let eval = transitEvaluation
        let tint: Color = switch eval.verdict {
        case .validThirdRegion: LioTheme.jade
        case .blockedSameOriginReturn, .invalidMainlandEndpoint: LioTheme.vermilion
        case .incomplete: LioTheme.inkSecondary
        }
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioChinaReadyT72Copy.transitSectionTitle(language), systemImage: "airplane.circle")
                .font(.headline)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)

            HStack(spacing: LioTheme.Spacing.sm) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(LioChinaReadyT72Copy.originLabel(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                    TextField("US / UK / JP", text: $originRegion)
                        .textFieldStyle(.roundedBorder)
                        .textInputAutocapitalization(.characters)
                        .autocorrectionDisabled()
                        .accessibilityIdentifier("lio.t72.transit.origin")
                }
                VStack(alignment: .leading, spacing: 4) {
                    Text(LioChinaReadyT72Copy.nextLabel(language))
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                    TextField("HK / JP / SG", text: $nextRegion)
                        .textFieldStyle(.roundedBorder)
                        .textInputAutocapitalization(.characters)
                        .autocorrectionDisabled()
                        .accessibilityIdentifier("lio.t72.transit.next")
                }
            }

            HStack(alignment: .top, spacing: LioTheme.Spacing.xs) {
                Image(systemName: eval.isEligiblePattern ? "checkmark.seal.fill" : "exclamationmark.triangle.fill")
                    .foregroundStyle(tint)
                    .accessibilityHidden(true)
                Text(LioChinaReadyT72Copy.transitVerdictHeadline(eval, language))
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(tint)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(LioTheme.Spacing.sm)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
            .accessibilityIdentifier("lio.t72.transit.verdict")
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    // MARK: - 3. NIA 24h Online Arrival Card EN/ZH Anti-Phishing Helper

    private var niaAntiPhishingCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioChinaReadyT72Copy.niaSectionTitle(language), systemImage: "checkmark.shield")
                .font(.headline)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)

            Text(LioChinaReadyT72Copy.niaAntiPhishingWarning(language))
                .font(.caption.weight(.semibold))
                .foregroundStyle(LioTheme.vermilion)
                .fixedSize(horizontal: false, vertical: true)
                .padding(LioTheme.Spacing.xs)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                .accessibilityIdentifier("lio.t72.nia.warning")

            ForEach(LioNIAFieldGuideItem.all) { field in
                VStack(alignment: .leading, spacing: 2) {
                    Text(field.labelZH)
                        .font(.caption.weight(.bold))
                        .foregroundStyle(LioTheme.ink)
                    Text(field.labelEN)
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                    Text(field.tip.text(language))
                        .font(.caption2)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.vertical, 2)
            }

            if let safeHotelCopy {
                Button {
                    UIPasteboard.general.string = safeHotelCopy
                    copiedHotel = true
                } label: {
                    Label(
                        copiedHotel ? LioChinaReadyT72Copy.copiedBadge(language) : "\(LioChinaReadyT72Copy.copyHotelAddressCTA(language)): \(safeHotelCopy)",
                        systemImage: copiedHotel ? "checkmark" : "doc.on.doc"
                    )
                    .font(.caption.weight(.semibold))
                    .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(LioSecondaryButtonStyle())
                .accessibilityIdentifier("lio.t72.nia.copy-hotel")
            }

            if let officialURL = LioChinaReadyT72Rules.verifiedOfficialNIAURL {
                Button {
                    openURL(officialURL)
                } label: {
                    Label(LioChinaReadyT72Copy.openOfficialNIA(language), systemImage: "safari")
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.t72.nia.open-official")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    // MARK: - 4. iOS 26 Offline Language Pack + Encrypted Credential Mirror

    private var offlinePrepCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(LioChinaReadyT72Copy.offlinePrepTitle(language), systemImage: "lock.shield")
                .font(.headline)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)

            if translationStatus == .installed {
                Label(LioChinaReadyT72Copy.languagePackInstalled(language), systemImage: "checkmark.circle.fill")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                if let hint = translationStatus.hint(source: .chinese, target: targetTranslationLanguage, language: language) {
                    Text(hint)
                        .font(.caption)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if translationStatus == .supported {
                    Button {
                        prepareLanguageTrigger += 1
                    } label: {
                        Label(LioChinaReadyT72Copy.downloadLanguagePackCTA(language), systemImage: "arrow.down.circle")
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .accessibilityIdentifier("lio.t72.offline.download-lang")
                }
            }

            Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth)

            if let mirroredCount {
                Text(LioChinaReadyT72Copy.mirrorSavedStatus(count: mirroredCount, language))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(LioTheme.jade)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.t72.vault.status")
            }

            if let mirrorErrorText {
                Text(mirrorErrorText)
                    .font(.caption)
                    .foregroundStyle(LioTheme.vermilion)
                    .fixedSize(horizontal: false, vertical: true)
            }

            if let vault {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Button {
                        Task {
                            let mirror = LioOfflineCredentialMirror.fromWalletSnapshot(
                                walletSnapshot,
                                languagePackReady: translationStatus == .installed
                            )
                            do {
                                try await vault.save(mirror)
                                mirroredCount = mirror.totalCredentialCount
                                mirrorErrorText = nil
                            } catch {
                                mirrorErrorText = LioChinaReadyT72Copy.mirrorErrorMessage(error, language)
                            }
                        }
                    } label: {
                        Label(LioChinaReadyT72Copy.mirrorCredentialsCTA(language), systemImage: "lock.fill")
                            .font(.caption.weight(.semibold))
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioPrimaryButtonStyle())
                    .accessibilityIdentifier("lio.t72.vault.seal")

                    if mirroredCount != nil {
                        Button(role: .destructive) {
                            Task {
                                do {
                                    try await vault.clear()
                                    mirroredCount = nil
                                    mirrorErrorText = nil
                                } catch {
                                    mirrorErrorText = LioChinaReadyT72Copy.mirrorErrorMessage(error, language)
                                }
                            }
                        } label: {
                            Text(LioChinaReadyT72Copy.clearMirrorCTA(language))
                                .font(.caption.weight(.semibold))
                                .frame(minHeight: 44)
                        }
                        .buttonStyle(LioSecondaryButtonStyle())
                        .accessibilityIdentifier("lio.t72.vault.clear")
                    }
                }
            } else {
                Text(LioChinaReadyT72Copy.mirrorSignInRequired(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.t72.vault.sign-in-required")
            }
        }
        .padding(LioTheme.Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}

private struct LioOfflineLanguagePrepareModifier: ViewModifier {
    let trigger: Int
    let target: LioTranslationLanguage
    let onCompleted: @Sendable @MainActor () -> Void

    @ViewBuilder
    func body(content: Content) -> some View {
        #if canImport(Translation)
        if #available(iOS 18.0, *), trigger > 0 {
            content.translationTask(
                TranslationSession.Configuration(
                    source: LioTranslationLanguage.chinese.localeLanguage,
                    target: target.localeLanguage
                ),
                action: Self.makePrepareAction(onCompleted: onCompleted)
            )
        } else {
            content
        }
        #else
        content
        #endif
    }

    #if canImport(Translation)
    @available(iOS 18.0, *)
    private nonisolated static func makePrepareAction(
        onCompleted: @escaping @Sendable @MainActor () -> Void
    ) -> (TranslationSession) async -> Void {
        { session in
            try? await session.prepareTranslation()
            await onCompleted()
        }
    }
    #endif
}
#endif
