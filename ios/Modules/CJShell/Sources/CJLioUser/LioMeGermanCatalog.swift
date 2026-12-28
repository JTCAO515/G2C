import Foundation

/// German translations for `LioMeText` entries shared across `LioMePages`, `LioMeUnderstanding`,
/// and `LioMeView` (kept in a separate catalog so `LioMeView.swift` remains untouched for parallel work).
enum LioMeGermanCatalog {
    static let byEnglish: [String: String] = [
        "ICP Filing No.": "ICP-Registrierungsnr.",
        "What Lio knows about you": "Was Lio über dich weiß",
        "Pause memory": "Erinnerung pausieren",
        "Turn on memory": "Erinnerung aktivieren",
        "Delete all memories": "Alle Erinnerungen löschen",
        "How Lio sees you": "Wie Lio dich sieht",
        "What should Lio call you?": "Wie soll Lio dich nennen?",
        "Your birth month and year": "Dein Geburtsmonat und -jahr",
        "Export my data": "Meine Daten exportieren",
        "Account": "Konto",
        "General": "Allgemein",
        "Reminders": "Erinnerungen",
        "Notifications": "Mitteilungen",
        "AI and memory": "KI und Erinnerung",
        "AI processing": "KI-Verarbeitung",
        "Privacy": "Datenschutz",
        "Location": "Standort",
        "Privacy and data": "Datenschutz und Daten",
        "Report a problem": "Problem melden",
        "Help and feedback": "Hilfe und Feedback",
        "Privacy policy": "Datenschutzerklärung",
        "Terms of Service": "Nutzungsbedingungen",
        "Go2China plans": "Go2China-Tarife",
        "Version": "Version",
        "About": "Über die App",
        "Name": "Name",
        "Birth month and year": "Geburtsmonat und -jahr",
        "Personal information": "Persönliche Angaben",
        "Your data": "Deine Daten",
        "Sign out": "Abmelden",
        "Delete account": "Konto löschen",
        "Danger zone": "Gefahrenbereich",
        "I avoid spicy food": "Ich meide scharfes Essen",
        "Food preferences": "Essensvorlieben",
        "Saved on Dec 15, 2026 · Source: you asked Lio to remember it":
            "Gespeichert am 15. Dez. 2026 · Quelle: auf deinen Wunsch gemerkt",
        "I prefer slow-paced trips": "Ich bevorzuge entspanntes Reisetempo",
        "Travel pace": "Reisetempo",
        "Saved on Dec 14, 2026 · Source: this trip’s chat":
            "Gespeichert am 14. Dez. 2026 · Quelle: Chat dieser Reise",
        "I like museums": "Ich mag Museen",
        "Interests": "Interessen",
        "Saved on Dec 13, 2026 · Source: you asked Lio to remember it":
            "Gespeichert am 13. Dez. 2026 · Quelle: auf deinen Wunsch gemerkt",
        "Basics": "Grunddaten",
        "What you most often need help with": "Wobei du am häufigsten Hilfe möchtest",
        "Food and health": "Essen und Gesundheit",
        "Travel and companions": "Reise und Begleitung",
        "Preferences and habits": "Vorlieben und Gewohnheiten",
        "What you filled in": "Deine Angaben",
        "What Lio remembers": "Was Lio sich gemerkt hat",
    ]

    static func german(for english: String) -> String {
        byEnglish[english] ?? english
    }
}
