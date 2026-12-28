import Foundation

/// Presentation categories for typed progress. Free-form server copy is never classified.
enum LioThinkingCategory: Equatable {
    case none, place, weather, travelTime, memory, saving, planningDay(Int)

    init(status: LioTurn.Status) {
        switch status {
        case .working(.places): self = .place
        case .working(.weather): self = .weather
        case .working(.directions): self = .travelTime
        default: self = .none
        }
    }
}

enum LioThinkingGaze: Equatable {
    case idle, left, up, right, down, closed
}

struct LioThinkingCopy {
    let english: String
    let chinese: String
    let french: String
    let japanese: String
    let russian: String
    let spanish: String
    let korean: String
    let german: String
    let gaze: LioThinkingGaze
    var symbol: String? = nil

    init(_ category: LioThinkingCategory) {
        switch category {
        case .none:
            self.init(
                en: "Thinking…", zh: "在想…",
                fr: "Réflexion…", ja: "考えています…",
                ru: "Думаю…", es: "Pensando…",
                ko: "생각하는 중…", de: "Überlege…",
                gaze: .idle
            )
        case .place:
            self.init(
                en: "Looking at the map…", zh: "在看地图…",
                fr: "Je regarde la carte…", ja: "地図を見ています…",
                ru: "Смотрю на карту…", es: "Mirando el mapa…",
                ko: "지도를 보는 중…", de: "Schau auf die Karte…",
                gaze: .left, symbol: "map"
            )
        case .weather:
            self.init(
                en: "Checking the weather for those days…", zh: "看看那几天的天气…",
                fr: "Je vérifie la météo pour ces jours…", ja: "その日の天気を確認しています…",
                ru: "Проверяю погоду на эти дни…", es: "Comprobando el clima para esos días…",
                ko: "그날 날씨를 확인하는 중…", de: "Prüfe das Wetter für diese Tage…",
                gaze: .up, symbol: "cloud"
            )
        case .travelTime:
            self.init(
                en: "Working out travel times…", zh: "在算路上要多久…",
                fr: "Je calcule les temps de trajet…", ja: "移動時間を計算しています…",
                ru: "Считаю время в пути…", es: "Calculando tiempos de traslado…",
                ko: "이동 시간을 계산하는 중…", de: "Berechne die Fahrzeiten…",
                gaze: .right, symbol: "point.topleft.down.to.point.bottomright.curvepath"
            )
        case .memory:
            self.init(
                en: "Flipping through your passport…", zh: "翻翻你的护照…",
                fr: "Je consulte vos préférences…", ja: "旅のメモを確認しています…",
                ru: "Просматриваю ваши заметки…", es: "Revisando tus notas de viaje…",
                ko: "여행 기록을 살펴보는 중…", de: "Schau in deine Reisenotizen…",
                gaze: .down, symbol: "bookmark"
            )
        case .saving:
            self.init(
                en: "Stamping it…", zh: "盖章中…",
                fr: "Validation en cours…", ja: "保存しています…",
                ru: "Сохраняю…", es: "Guardando…",
                ko: "저장하는 중…", de: "Wird festgehalten…",
                gaze: .closed
            )
        case .planningDay(let day):
            self.init(
                en: "Putting Day \(day) together…", zh: "在排第 \(day) 天…",
                fr: "Je prépare le jour \(day)…", ja: "\(day)日目を組んでいます…",
                ru: "Собираю день \(day)…", es: "Organizando el día \(day)…",
                ko: "\(day)일차 일정을 짜는 중…", de: "Plane Tag \(day)…",
                gaze: .idle
            )
        }
    }

    private init(
        en: String, zh: String, fr: String, ja: String,
        ru: String, es: String, ko: String, de: String,
        gaze: LioThinkingGaze, symbol: String? = nil
    ) {
        self.english = en
        self.chinese = zh
        self.french = fr
        self.japanese = ja
        self.russian = ru
        self.spanish = es
        self.korean = ko
        self.german = de
        self.gaze = gaze
        self.symbol = symbol
    }

    func status(elapsed: TimeInterval, serverText: String?, language: LioLanguage) -> LioThinkingPhase {
        if elapsed >= LioThinkingPhase.longAfter {
            return LioThinkingPhase.at(elapsed, progress: serverText, language: language)
        }
        let source = serverText?.trimmingCharacters(in: .whitespacesAndNewlines)
        let fallback = language.pick(
            en: english, zh: chinese, fr: french, ja: japanese,
            ru: russian, es: spanish, ko: korean, de: german
        )
        let text = source.flatMap { $0.isEmpty ? nil : $0 } ?? fallback
        return LioThinkingPhase.at(elapsed, progress: text, language: language)
    }
}
