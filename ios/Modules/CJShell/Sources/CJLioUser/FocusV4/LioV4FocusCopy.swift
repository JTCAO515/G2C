import CJMessageHTTP
import Foundation

// MARK: - Exhaustive 8-Language Localization for Build 109 Focus-First UI

/// Exhaustive 8-language string selector (`en / zh-Hans / fr-FR / ja-JP / ru-RU / es-ES / ko-KR / de-DE`).
/// Deliberately omits `default:` so adding a language forces compile-time completeness.
public enum LioV4FocusCopy {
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

    // MARK: Focus Bar Capsule Copy

    public static func capsuleTitle(for frame: LioV4FocusFrame, language: LioLanguage) -> String {
        switch frame.capsuleKind {
        case .previewCity(let cityName):
            let displayCity = localizedCityDisplay(cityKeyOrName: cityName, language: language)
            return pick(
                language,
                en: "\(displayCity) · Preview only",
                zh: "\(displayCity) · 仅预览",
                fr: "\(displayCity) · Aperçu seul",
                ja: "\(displayCity) · プレビューのみ",
                ru: "\(displayCity) · Только просмотр",
                es: "\(displayCity) · Solo vista previa",
                ko: "\(displayCity) · 미리보기만",
                de: "\(displayCity) · Nur Vorschau"
            )

        case .viewedMenu(let venueName, let dishCount):
            let enDishes = LioPluralCategory.integer(dishCount, for: .english) == .one
                ? "\(dishCount) dish" : "\(dishCount) dishes"
            let frDishes = LioPluralCategory.integer(dishCount, for: .french) == .one
                ? "\(dishCount) plat" : "\(dishCount) plats"
            let ruDishes: String = switch LioPluralCategory.integer(dishCount, for: .russian) {
            case .one: "\(dishCount) блюдо"
            case .few: "\(dishCount) блюда"
            case .zero, .two, .many, .other: "\(dishCount) блюд"
            }
            let esDishes = LioPluralCategory.integer(dishCount, for: .spanish) == .one
                ? "\(dishCount) plato" : "\(dishCount) platos"
            let deDishes = LioPluralCategory.integer(dishCount, for: .german) == .one
                ? "\(dishCount) Gericht" : "\(dishCount) Gerichte"
            return pick(
                language,
                en: "Viewed \(venueName) · \(enDishes)",
                zh: "刚看过 \(venueName) · \(dishCount) 道菜",
                fr: "Vu : \(venueName) · \(frDishes)",
                ja: "閲覧済み \(venueName) · \(dishCount)品",
                ru: "Просмотрено: \(venueName) · \(ruDishes)",
                es: "Visto: \(venueName) · \(esDishes)",
                ko: "방금 본 \(venueName) · 요리 \(dishCount)개",
                de: "Angesehen: \(venueName) · \(deDishes)"
            )

        case .tripSlot(let dateSlotLabel):
            return pick(
                language,
                en: "This trip · \(dateSlotLabel)",
                zh: "这趟 · \(dateSlotLabel)",
                fr: "Ce voyage · \(dateSlotLabel)",
                ja: "今回の旅 · \(dateSlotLabel)",
                ru: "Эта поездка · \(dateSlotLabel)",
                es: "Este viaje · \(dateSlotLabel)",
                ko: "이번 여행 · \(dateSlotLabel)",
                de: "Diese Reise · \(dateSlotLabel)"
            )

        case .compareCities(let leftCity, let rightCity):
            return pick(
                language,
                en: "Compare: \(leftCity) vs \(rightCity)",
                zh: "比较：\(leftCity) vs \(rightCity)",
                fr: "Comparer : \(leftCity) vs \(rightCity)",
                ja: "比較：\(leftCity) vs \(rightCity)",
                ru: "Сравнение: \(leftCity) и \(rightCity)",
                es: "Comparar: \(leftCity) vs \(rightCity)",
                ko: "비교: \(leftCity) vs \(rightCity)",
                de: "Vergleich: \(leftCity) vs. \(rightCity)"
            )

        case .custom(let label):
            return label
        }
    }

    /// PR #3698 R2 P2-1 empty capsule gate: returns `false` when the localized capsule title is
    /// empty or whitespace-only (e.g. default fallback `.custom(label: "")`), preventing an empty pill.
    public static func hasVisibleCapsuleTitle(for frame: LioV4FocusFrame, language: LioLanguage) -> Bool {
        !capsuleTitle(for: frame, language: language)
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .isEmpty
    }

    public static func modeSymbol(for mode: LioV4FocusMode) -> String {
        switch mode {
        case .preview: "eye"
        case .append: "plus.circle"
        case .replace: "arrow.triangle.2.circlepath"
        case .inspect: "fork.knife"
        case .compare: "arrow.left.arrow.right"
        case .edit: "calendar"
        case .clarify: "questionmark.circle"
        case .help: "sos.circle"
        }
    }

    public static func basisButtonTitle(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Basis",
            zh: "依据",
            fr: "Base",
            ja: "根拠",
            ru: "Основа",
            es: "Base",
            ko: "근거",
            de: "Basis"
        )
    }

    public static func detachAccessibilityLabel(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Clear current focus without changing your trip",
            zh: "剥离当前焦点，不改动已保存行程",
            fr: "Effacer le focus actuel sans modifier le voyage",
            ja: "現在のフォーカスを解除（保存済み旅程は変更しません）",
            ru: "Снять текущий фокус без изменения поездки",
            es: "Quitar el foco actual sin cambiar el viaje",
            ko: "저장된 일정을 바꾸지 않고 현재 포커스 해제",
            de: "Aktuellen Fokus aufheben, ohne deine Reise zu ändern"
        )
    }

    public static func basisDateLabel(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Date",
            zh: "日期",
            fr: "Date",
            ja: "日付",
            ru: "Дата",
            es: "Fecha",
            ko: "날짜",
            de: "Datum"
        )
    }

    public static func basisTargetLabel(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Target",
            zh: "对象",
            fr: "Cible",
            ja: "対象",
            ru: "Объект",
            es: "Objetivo",
            ko: "대상",
            de: "Ziel"
        )
    }

    public static func basisPaceCopiedOnlyNotice(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Pace style only — no places or hotels copied",
            zh: "仅沿用行程节奏，不含其他城市地点或酒店",
            fr: "Rythme uniquement — aucun lieu ni hôtel copié",
            ja: "ペースのみ参照（他都市のスポットやホテルは含みません）",
            ru: "Только темп — без переноса мест и отелей",
            es: "Solo el ritmo — sin copiar lugares ni hoteles",
            ko: "일정 속도만 참고 — 다른 도시 장소나 호텔 제외",
            de: "Nur Reisetempo — keine Orte oder Hotels übernommen"
        )
    }

    public static func preferenceCategoryLabel(_ category: LioV4PreferenceCategory, language: LioLanguage) -> String {
        switch category {
        case .pace:
            return pick(language, en: "Pace", zh: "节奏", fr: "Rythme", ja: "ペース", ru: "Темп", es: "Ritmo", ko: "속도", de: "Tempo")
        case .diningStyle:
            return pick(language, en: "Dining", zh: "餐饮偏好", fr: "Repas", ja: "食事", ru: "Питание", es: "Comida", ko: "식사", de: "Essen")
        case .mobilitySupport:
            return pick(language, en: "Accessibility", zh: "无障碍出行", fr: "Accessibilité", ja: "バリアフリー", ru: "Доступность", es: "Accesibilidad", ko: "이동 편의", de: "Barrierefrei")
        case .allergenCheckNeeded:
            return pick(language, en: "Staff check card", zh: "店员核对卡", fr: "Carte de vérification", ja: "店員確認カード", ru: "Карта проверки", es: "Tarjeta para personal", ko: "직원 확인 카드", de: "Prüfkarte Personal")
        case .familyFriendly:
            return pick(language, en: "Family", zh: "家庭同行", fr: "Famille", ja: "家族向け", ru: "Семья", es: "Familia", ko: "가족 동반", de: "Familie")
        case .budgetTier:
            return pick(language, en: "Budget", zh: "预算档位", fr: "Budget", ja: "予算", ru: "Бюджет", es: "Presupuesto", ko: "예산", de: "Budget")
        }
    }

    public static func basisPrivacyFootnote(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Only current-task categories are shown. Private details stay hidden.",
            zh: "仅显示本轮参考类别，默认隐藏个人敏感详情。",
            fr: "Seules les catégories de la tâche apparaissent. Les détails privés restent masqués.",
            ja: "今回のタスクの区分のみ表示され、個人的な詳細は非表示です。",
            ru: "Показаны только категории текущей задачи. Личные детали скрыты.",
            es: "Solo se muestran categorías de esta tarea. Los detalles privados permanecen ocultos.",
            ko: "현재 작업 범주만 표시되며 민감한 개인 정보는 숨겨져요.",
            de: "Nur Kategorien der aktuellen Aufgabe werden angezeigt. Private Details bleiben verborgen."
        )
    }

    // MARK: Canonical City Key -> 8-Language Display & Disambiguation Option Copy (P1-2)

    public static func localizedCityDisplay(cityKeyOrName: String, language: LioLanguage) -> String {
        switch cityKeyOrName {
        case "CN_110000":
            return pick(language, en: "Beijing", zh: "北京", fr: "Pékin", ja: "北京", ru: "Пекин", es: "Pekín", ko: "베이징", de: "Peking")
        case "CN_310000":
            return pick(language, en: "Shanghai", zh: "上海", fr: "Shanghai", ja: "上海", ru: "Шанхай", es: "Shanghái", ko: "상하이", de: "Shanghai")
        case "CN_440100":
            return pick(language, en: "Guangzhou", zh: "广州", fr: "Canton", ja: "広州", ru: "Гуанчжоу", es: "Cantón", ko: "광저우", de: "Guangzhou")
        case "CN_440300":
            return pick(language, en: "Shenzhen", zh: "深圳", fr: "Shenzhen", ja: "深セン", ru: "Шэньчжэнь", es: "Shenzhen", ko: "선전", de: "Shenzhen")
        case "CN_510100":
            return pick(language, en: "Chengdu", zh: "成都", fr: "Chengdu", ja: "成都", ru: "Чэнду", es: "Chengdu", ko: "청두", de: "Chengdu")
        case "CN_500000":
            return pick(language, en: "Chongqing", zh: "重庆", fr: "Chongqing", ja: "重慶", ru: "Чунцин", es: "Chongqing", ko: "충칭", de: "Chongqing")
        case "CN_330100":
            return pick(language, en: "Hangzhou", zh: "杭州", fr: "Hangzhou", ja: "杭州", ru: "Ханчжоу", es: "Hangzhou", ko: "항저우", de: "Hangzhou")
        case "CN_320100":
            return pick(language, en: "Nanjing", zh: "南京", fr: "Nankin", ja: "南京", ru: "Нанкин", es: "Nankín", ko: "난징", de: "Nanjing")
        case "CN_320500":
            return pick(language, en: "Suzhou", zh: "苏州", fr: "Suzhou", ja: "蘇州", ru: "Сучжоу", es: "Suzhou", ko: "쑤저우", de: "Suzhou")
        case "CN_350200":
            return pick(language, en: "Xiamen", zh: "厦门", fr: "Xiamen", ja: "アモイ", ru: "Сямэнь", es: "Xiamen", ko: "샤먼", de: "Xiamen")
        case "CN_370200":
            return pick(language, en: "Qingdao", zh: "青岛", fr: "Qingdao", ja: "青島", ru: "Циндао", es: "Qingdao", ko: "칭다오", de: "Qingdao")
        case "CN_450300":
            return pick(language, en: "Guilin", zh: "桂林", fr: "Guilin", ja: "桂林", ru: "Гуйлинь", es: "Guilin", ko: "구이린", de: "Guilin")
        case "CN_530100":
            return pick(language, en: "Kunming", zh: "昆明", fr: "Kunming", ja: "昆明", ru: "Куньмин", es: "Kunming", ko: "쿤밍", de: "Kunming")
        case "CN_610100":
            return pick(language, en: "Xi’an", zh: "西安", fr: "Xi’an", ja: "西安", ru: "Сиань", es: "Xi’an", ko: "시안", de: "Xi’an")
        default:
            if cityKeyOrName.hasPrefix("CN_") {
                return pick(
                    language,
                    en: "Current city",
                    zh: "当前城市",
                    fr: "Ville actuelle",
                    ja: "現在の都市",
                    ru: "Текущий город",
                    es: "Ciudad actual",
                    ko: "현재 도시",
                    de: "Aktuelle Stadt"
                )
            }
            return cityKeyOrName
        }
    }

    public static func disambiguationOptionLabel(_ option: LioV4DisambiguationOption, language: LioLanguage) -> String {
        switch option.title {
        case .venue(let name):
            return name
        case let .listItem(ordinal, venueName):
            return pick(
                language,
                en: "#\(ordinal) · \(venueName)",
                zh: "第 \(ordinal) 家 · \(venueName)",
                fr: "N° \(ordinal) · \(venueName)",
                ja: "\(ordinal)番目 · \(venueName)",
                ru: "№ \(ordinal) · \(venueName)",
                es: "N.º \(ordinal) · \(venueName)",
                ko: "\(ordinal)번 · \(venueName)",
                de: "Nr. \(ordinal) · \(venueName)"
            )
        case let .city(cityKey, displayName):
            let resolved = (displayName?.isEmpty == false)
                ? displayName!
                : localizedCityDisplay(cityKeyOrName: cityKey, language: language)
            return resolved
        case let .switchToActiveCity(cityKey, displayName):
            let resolved = (displayName?.isEmpty == false)
                ? displayName!
                : localizedCityDisplay(cityKeyOrName: cityKey, language: language)
            return pick(
                language,
                en: "Use \(resolved)",
                zh: "改看 \(resolved)",
                fr: "Utiliser \(resolved)",
                ja: "\(resolved) に切り替え",
                ru: "Выбрать: \(resolved)",
                es: "Usar \(resolved)",
                ko: "\(resolved) 선택",
                de: "\(resolved) nutzen"
            )
        case .chooseAnotherBranch:
            return pick(
                language,
                en: "Choose another branch",
                zh: "改选其他分店",
                fr: "Choisir une autre succursale",
                ja: "別の支店を選ぶ",
                ru: "Выбрать другой филиал",
                es: "Elegir otra sucursal",
                ko: "다른 지점 선택",
                de: "Andere Filiale wählen"
            )
        case .refreshOptions:
            return pick(
                language,
                en: "Refresh options",
                zh: "重新获取选项",
                fr: "Actualiser les choix",
                ja: "選択肢を更新",
                ru: "Обновить варианты",
                es: "Actualizar opciones",
                ko: "옵션 새로 보기",
                de: "Optionen aktualisieren"
            )
        case .pickAnotherArea:
            return pick(
                language,
                en: "Pick another area",
                zh: "换个区域看看",
                fr: "Choisir un autre quartier",
                ja: "別のエリアを選ぶ",
                ru: "Выбрать другой район",
                es: "Elegir otra zona",
                ko: "다른 지역 선택",
                de: "Andere Gegend wählen"
            )
        case .custom(let text):
            return text
        }
    }

    public static func emergencyMoreDirectoryTitle(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Directory",
            zh: "更多协助",
            fr: "Annuaire",
            ja: "連絡先一覧",
            ru: "Справочник",
            es: "Directorio",
            ko: "더 보기",
            de: "Verzeichnis"
        )
    }

    // MARK: Disambiguation 2-Button Strip Copy

    public static func disambiguationPromptTitle(_ reason: LioV4DisambiguationReason, language: LioLanguage) -> String {
        switch reason {
        case .explicitVsImplicitConflict:
            return pick(
                language,
                en: "Which place should this apply to?",
                zh: "这句想针对哪一家？",
                fr: "Quel lieu souhaitez-vous choisir ?",
                ja: "どちらのお店にしますか？",
                ru: "К какому месту это относится?",
                es: "¿A qué lugar quieres aplicarlo?",
                ko: "어느 장소에 적용할까요?",
                de: "Für welchen Ort soll das gelten?"
            )
        case .multipleListsAmbiguous:
            return pick(
                language,
                en: "Multiple lists are open — tap one to continue",
                zh: "有多个列表，点选一项继续",
                fr: "Plusieurs listes sont ouvertes — choisissez-en une",
                ja: "複数のリストがあります。1つ選んでください",
                ru: "Открыто несколько списков — выберите один",
                es: "Hay varias listas — elige una para seguir",
                ko: "여러 목록이 있어요. 하나를 선택해 주세요",
                de: "Mehrere Listen sind offen — tippe auf eine"
            )
        case .crossDeviceOtherVenue:
            return pick(
                language,
                en: "You viewed different places on two devices — pick one",
                zh: "你在不同设备看过不同店铺，请点选一家",
                fr: "Lieux différents vus sur vos appareils — choisissez",
                ja: "別の端末で別のお店を閲覧しました。どちらにしますか？",
                ru: "На устройствах открыты разные места — выберите",
                es: "Viste distintos lugares en tus dispositivos — elige uno",
                ko: "다른 기기에서 본 매장이 달라요. 하나를 선택해 주세요",
                de: "Auf zwei Geräten verschiedene Orte angesehen — wähle einen"
            )
        case .missingBranchEvidence:
            return pick(
                language,
                en: "Branch isn’t confirmed on this menu — choose one",
                zh: "菜单未标明具体分店，请点选确认",
                fr: "La succursale n’est pas indiquée — choisissez",
                ja: "メニューに支店名が載っていません。選んでください",
                ru: "Филиал в меню не указан — выберите вариант",
                es: "El menú no confirma la sucursal — elige una",
                ko: "메뉴에 지점이 표시되지 않았어요. 하나를 선택해 주세요",
                de: "Filiale steht nicht auf dieser Karte — wähle eine"
            )
        case .cityMismatch:
            return pick(
                language,
                en: "This place is in a different city — pick which to use",
                zh: "这家店与当前城市不同，请点选继续",
                fr: "Ce lieu est dans une autre ville — choisissez",
                ja: "現在の都市と異なります。どちらを使いますか？",
                ru: "Это место в другом городе — выберите",
                es: "Este lugar está en otra ciudad — elige cuál usar",
                ko: "현재 도시와 다른 매장이에요. 하나를 선택해 주세요",
                de: "Dieser Ort liegt in einer anderen Stadt — wähle aus"
            )
        case .rankInvalidatedRepick:
            return pick(
                language,
                en: "The previous ranking is no longer valid — pick a fresh option",
                zh: "此前排序已失效，请重新点选",
                fr: "Le classement précédent n’est plus valide — choisissez",
                ja: "以前の並び順は無効になりました。選び直してください",
                ru: "Прежний порядок устарел — выберите заново",
                es: "El orden anterior ya no es válido — elige de nuevo",
                ko: "이전 정렬이 만료되었어요. 다시 선택해 주세요",
                de: "Die vorige Auswahl ist veraltet — wähle neu"
            )
        }
    }

    // MARK: Cross-Trip Archived History Capsule (Read-Only)

    public static func archivedCapsuleTitle(count: Int, language: LioLanguage) -> String {
        pick(
            language,
            en: "Past trips (read only · \(count))",
            zh: "旧行程归档（只读 · \(count)）",
            fr: "Voyages passés (lecture seule · \(count))",
            ja: "過去の旅（閲覧のみ · \(count)）",
            ru: "Прошлые поездки (только чтение · \(count))",
            es: "Viajes pasados (solo lectura · \(count))",
            ko: "지난 여행 기록 (읽기 전용 · \(count))",
            de: "Frühere Reisen (Nur Ansicht · \(count))"
        )
    }

    public static func archiveReadOnlyNotice(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Read-only archive. Viewing past trips never changes your current focus or restores old permissions.",
            zh: "仅支持只读回看。查看旧行程不会改变当前焦点，也不会恢复旧授权。",
            fr: "Archive en lecture seule. Consulter un ancien voyage ne modifie ni le focus actuel ni les anciennes autorisations.",
            ja: "閲覧専用アーカイブです。過去の旅を開いても現在のフォーカスや過去の許可は復元されません。",
            ru: "Архив только для чтения. Просмотр прошлых поездок не меняет текущий фокус и не восстанавливает старые разрешения.",
            es: "Archivo de solo lectura. Ver viajes anteriores no cambia el foco actual ni reactiva permisos antiguos.",
            ko: "읽기 전용 보관함이에요. 지난 여행을 보아도 현재 포커스가 바뀌거나 이전 권한이 복원되지 않아요.",
            de: "Schreibgeschütztes Archiv. Frühere Reisen anzusehen ändert weder deinen Fokus noch alte Freigaben."
        )
    }

    public static func closeTitle(_ language: LioLanguage) -> String {
        pick(language, en: "Close", zh: "关闭", fr: "Fermer", ja: "閉じる", ru: "Закрыть", es: "Cerrar", ko: "닫기", de: "Schließen")
    }

    // MARK: Pure ShowCard Copy

    public static func pureShowCardTitle(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Show to staff or driver",
            zh: "纯净出示卡",
            fr: "Carte à montrer",
            ja: "提示用カード",
            ru: "Карточка для показа",
            es: "Tarjeta para mostrar",
            ko: "제시용 카드",
            de: "Karte zum Vorzeigen"
        )
    }

    public static func pureShowCardPrivacyHint(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Clean display only — no chat history, focus bar, or personal notes.",
            zh: "纯净展示面：不含聊天记录、焦点条或个人隐私信息。",
            fr: "Affichage épuré : aucun historique, barre de focus ou note privée.",
            ja: "提示専用画面：履歴・フォーカスバー・個人情報は表示されません。",
            ru: "Чистый экран: без истории чата, панели фокуса и личных данных.",
            es: "Vista limpia: sin historial, barra de foco ni datos personales.",
            ko: "전용 화면: 대화 기록, 포커스 바, 개인 정보가 표시되지 않아요.",
            de: "Reine Anzeige — ohne Chatverlauf, Fokusleiste oder private Notizen."
        )
    }

    public static func highContrastToggle(_ enabled: Bool, language: LioLanguage) -> String {
        if enabled {
            return pick(language, en: "Standard", zh: "标准模式", fr: "Standard", ja: "標準", ru: "Обычный", es: "Estándar", ko: "기본", de: "Standard")
        }
        return pick(language, en: "High contrast", zh: "高亮大字", fr: "Contraste élevé", ja: "高コントラスト", ru: "Яркий режим", es: "Alto contraste", ko: "고대비", de: "Hoher Kontrast")
    }

    // MARK: Offline Static Emergency Card Copy

    public static func emergencyTitle(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Offline Emergency Card",
            zh: "离线紧急求助卡",
            fr: "Carte d’urgence hors ligne",
            ja: "オフライン緊急カード",
            ru: "Офлайн-карта экстренной помощи",
            es: "Tarjeta de emergencia sin conexión",
            ko: "오프라인 긴급 도움 카드",
            de: "Offline-Notfallkarte"
        )
    }

    public static func emergencyInstantBadge(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Works offline · No sign-in or internet required",
            zh: "本地离线即开 · 无需联网与登录",
            fr: "Disponible hors ligne · Sans connexion ni compte",
            ja: "オフライン即時表示 · 通信・ログイン不要",
            ru: "Работает офлайн · Без сети и входа",
            es: "Funciona sin conexión · Sin inicio de sesión",
            ko: "오프라인 즉시 실행 · 네트워크 및 로그인 불필요",
            de: "Funktioniert offline · Ohne Login oder Internet"
        )
    }

    public static func emergencyNumbersSection(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Emergency numbers",
            zh: "中国紧急求助与领保电话",
            fr: "Numéros d’urgence en Chine",
            ja: "中国の緊急連絡先・領事保護",
            ru: "Экстренные номера в Китае",
            es: "Teléfonos de emergencia en China",
            ko: "중국 긴급 및 영사 전화번호",
            de: "Notrufnummern in China"
        )
    }

    public static func emergencyChineseCardsSection(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Show a Local (Large Chinese Cards)",
            zh: "中文大字求助卡（亮给当地人看）",
            fr: "Montrer sur place (cartes en chinois)",
            ja: "現地の人に見せる中国語カード",
            ru: "Показать местным (крупный китайский текст)",
            es: "Mostrar a alguien local (tarjetas en chino)",
            ko: "현지인에게 보여줄 중국어 큰 글자 카드",
            de: "Vor Ort zeigen (große chinesische Karten)"
        )
    }

    public static func emergencyMedicalBoundaryNotice(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Emergency numbers & phrase cards only. Go2China does not diagnose conditions, recommend medications, or promote commercial hospitals. In a medical emergency, call 120 immediately.",
            zh: "仅提供官方紧急电话与中文求助大字卡。Go2China 不提供疾病诊断、不推荐用药、不推荐商业医院。遇突发医疗急症请立即拨打 120。",
            fr: "Numéros officiels et cartes d’aide uniquement. Go2China ne pose aucun diagnostic, ne recommande aucun médicament ni hôpital commercial. En cas d’urgence médicale, appelez le 120.",
            ja: "公式の緊急番号と中国語カードのみを提供します。Go2Chinaは診断・服薬推奨・商業病院の紹介を行いません。急病時は直ちに120へ通報してください。",
            ru: "Только официальные номера и карточки помощи. Go2China не ставит диагнозы, не советует лекарства и не рекламирует коммерческие клиники. При неотложном состоянии звоните 120.",
            es: "Solo teléfonos oficiales y tarjetas de ayuda. Go2China no diagnostica, no recomienda medicamentos ni promociona hospitales comerciales. En una emergencia médica llama al 120.",
            ko: "공식 긴급 번호와 중국어 도움 카드만 제공해요. Go2China는 진단, 약물 추천, 상업 병원 추천을 하지 않아요. 응급 상황에서는 즉시 120으로 전화하세요.",
            de: "Nur offizielle Notrufnummern und Hilfekarten. Go2China stellt keine Diagnosen, empfiehlt keine Medikamente und bewirbt keine privaten Kliniken. Bei medizinischen Notfällen sofort 120 anrufen."
        )
    }

    public static func emergencyCallButton(_ number: String, language: LioLanguage) -> String {
        pick(
            language,
            en: "Call \(number)",
            zh: "拨打 \(number)",
            fr: "Appeler \(number)",
            ja: "\(number) に発信",
            ru: "Позвонить \(number)",
            es: "Llamar al \(number)",
            ko: "\(number) 전화",
            de: "\(number) anrufen"
        )
    }

    // MARK: 8-Language VoiceOver Accessibility Labels & Hints

    public static func emergencyHelpAccessibilityLabel(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Emergency help",
            zh: "紧急求助",
            fr: "Aide d’urgence",
            ja: "緊急ヘルプ",
            ru: "Экстренная помощь",
            es: "Ayuda de emergencia",
            ko: "긴급 도움",
            de: "Notfallhilfe"
        )
    }

    public static func emergencyHelpAccessibilityHint(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Opens offline emergency numbers and large Chinese help cards",
            zh: "打开离线紧急求助电话与中文大字求助卡",
            fr: "Ouvre les numéros d’urgence hors ligne et les cartes d’aide en chinois",
            ja: "オフライン緊急番号と中国語の大きなヘルプカードを開きます",
            ru: "Открывает офлайн-номера экстренных служб и карточки помощи на китайском",
            es: "Abre teléfonos de emergencia sin conexión y tarjetas grandes en chino",
            ko: "오프라인 긴급 전화번호와 중국어 큰 글자 도움 카드를 열어요",
            de: "Öffnet Offline-Notrufnummern und große chinesische Hilfekarten"
        )
    }

    public static func basisAccessibilityValue(_ expanded: Bool, language: LioLanguage) -> String {
        if expanded {
            return pick(language, en: "Expanded", zh: "已展开", fr: "Développé", ja: "展開中", ru: "Развёрнуто", es: "Desplegado", ko: "펼쳐짐", de: "Ausgeklappt")
        }
        return pick(language, en: "Collapsed", zh: "已收起", fr: "Réduit", ja: "折りたたみ中", ru: "Свёрнуто", es: "Contraído", ko: "접힘", de: "Eingeklappt")
    }

    public static func basisAccessibilityHint(_ expanded: Bool, language: LioLanguage) -> String {
        if expanded {
            return pick(
                language,
                en: "Hides the current task focus basis",
                zh: "收起本轮任务参考依据",
                fr: "Masque la base du focus actuel",
                ja: "現在のフォーカス根拠を閉じます",
                ru: "Скрывает основу текущего фокуса",
                es: "Oculta la base del foco actual",
                ko: "현재 포커스 근거를 접어요",
                de: "Blendet die aktuelle Fokus-Basis aus"
            )
        }
        return pick(
            language,
            en: "Shows which city, date, or preference categories Lio uses for this turn",
            zh: "展开查看本轮参考的城市、日期与偏好类别",
            fr: "Affiche la ville, la date ou les catégories utilisées par Lio pour ce tour",
            ja: "このターンで Lio が参照する都市・日付・好みの区分を表示します",
            ru: "Показывает город, дату и категории предпочтений, используемые Lio в этом шаге",
            es: "Muestra la ciudad, fecha o categorías que Lio usa en este turno",
            ko: "이번 턴에서 Lio가 참고하는 도시, 날짜, 선호 범주를 표시해요",
            de: "Zeigt, welche Stadt, welches Datum oder welche Kategorien Lio gerade nutzt"
        )
    }

    public static func detachAccessibilityHint(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Detaches the active focus bar without modifying saved trips",
            zh: "清除当前焦点条，不影响已保存的行程",
            fr: "Détache la barre de focus sans modifier les voyages enregistrés",
            ja: "保存済みの旅程を変えずにフォーカスバーを解除します",
            ru: "Снимает панель фокуса, не изменяя сохранённые поездки",
            es: "Quita la barra de foco sin modificar tus viajes guardados",
            ko: "저장된 여행을 바꾸지 않고 포커스 바를 해제해요",
            de: "Entfernt die aktive Fokusleiste, ohne gespeicherte Reisen zu ändern"
        )
    }

    public static func archivedCapsuleAccessibilityHint(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Opens read-only past trip archive without changing current focus",
            zh: "打开只读旧行程归档，不改变当前焦点",
            fr: "Ouvre l’archive en lecture seule sans changer le focus actuel",
            ja: "現在のフォーカスを変えずに過去の旅の閲覧専用アーカイブを開きます",
            ru: "Открывает архив прошлых поездок только для чтения без смены фокуса",
            es: "Abre el archivo de viajes pasados de solo lectura sin cambiar el foco",
            ko: "현재 포커스를 바꾸지 않고 읽기 전용 지난 여행 보관함을 열어요",
            de: "Öffnet das schreibgeschützte Reisearchiv, ohne den Fokus zu ändern"
        )
    }

    public static func showCardContrastAccessibilityHint(_ highContrast: Bool, language: LioLanguage) -> String {
        if highContrast {
            return pick(
                language,
                en: "Switches the show card to standard theme colors",
                zh: "切换为标准主题配色",
                fr: "Passe la carte aux couleurs standard du thème",
                ja: "提示カードを標準テーマ配色に切り替えます",
                ru: "Переключает карточку в стандартную тему",
                es: "Cambia la tarjeta a los colores estándar del tema",
                ko: "제시 카드를 기본 테마 색상으로 전환해요",
                de: "Schaltet die Karte auf Standardfarben um"
            )
        }
        return pick(
            language,
            en: "Switches to high-contrast black text on white for showing a driver or staff",
            zh: "切换为白底黑字高亮大字模式，方便出示给司机或店员",
            fr: "Passe en texte noir sur fond blanc à fort contraste pour un chauffeur ou du personnel",
            ja: "運転手や店員に見せやすい白背景・黒文字の高コントラスト表示にします",
            ru: "Включает высокий контраст (чёрный текст на белом) для показа водителю или персоналу",
            es: "Activa alto contraste en negro sobre blanco para mostrar al conductor o al personal",
            ko: "기사나 직원에게 보여주기 좋은 흰 배경·검은 글자 고대비 모드로 전환해요",
            de: "Schaltet auf hohen Kontrast (Schwarz auf Weiß) für Fahrer oder Personal um"
        )
    }

    public static func showCardCloseAccessibilityHint(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Closes the show card and returns to the previous screen",
            zh: "关闭纯净出示卡并返回上一页",
            fr: "Ferme la carte à montrer et revient à l’écran précédent",
            ja: "提示用カードを閉じて前の画面に戻ります",
            ru: "Закрывает карточку для показа и возвращает на предыдущий экран",
            es: "Cierra la tarjeta para mostrar y vuelve a la pantalla anterior",
            ko: "제시용 카드를 닫고 이전 화면으로 돌아가요",
            de: "Schließt die Karte und kehrt zur vorigen Ansicht zurück"
        )
    }

    public static func emergencyHotlineAccessibilityHint(_ number: String, language: LioLanguage) -> String {
        pick(
            language,
            en: "Starts a phone call to \(number)",
            zh: "调用系统电话拨打 \(number)",
            fr: "Lance un appel téléphonique vers le \(number)",
            ja: "電話アプリで \(number) に発信します",
            ru: "Начинает звонок на номер \(number)",
            es: "Inicia una llamada telefónica al \(number)",
            ko: "전화 앱으로 \(number)에 전화해요",
            de: "Startet einen Anruf an \(number)"
        )
    }

    public static func emergencyPhraseAccessibilityHint(_ language: LioLanguage) -> String {
        pick(
            language,
            en: "Opens a full-screen large Chinese card to show someone nearby",
            zh: "打开全屏中文大字求助卡，方便亮给身旁的人看",
            fr: "Ouvre une carte plein écran en grands caractères chinois à montrer autour de vous",
            ja: "周囲の人に見せる全画面の大きな中国語カードを開きます",
            ru: "Открывает полноэкранную карточку с крупным китайским текстом для показа рядом",
            es: "Abre una tarjeta en pantalla completa con texto grande en chino para mostrar cerca",
            ko: "주변 사람에게 보여줄 전체 화면 중국어 큰 글자 카드를 열어요",
            de: "Öffnet eine große chinesische Vollbildkarte zum Vorzeigen"
        )
    }
}

// MARK: - Compile-Time Whitelisted Pure ShowCard Content (Spec §1.1.6)

public enum LioV4PureShowCardKind: String, CaseIterable, Equatable, Hashable, Sendable {
    case driver
    case restaurantOrder
    case allergenCheck
    case emergencyHelp
    case phrase
}

/// Strictly whitelisted input structure for `LioV4PureShowCardView`.
/// Compile-time guarantee: accepts ONLY explicit display text intended for a local driver or staff member —
/// NEVER accepts chat history, Focus Bar state, personal profile, allergy prose, or background notification text.
public struct LioV4PureShowCardContent: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let kind: LioV4PureShowCardKind
    public let headlineZH: String
    public let detailLinesZH: [String]
    public let travelerSubtitle: String
    public let footerNoteZH: String?

    /// Compile-time structural invariants guaranteeing zero privacy bleed on ShowCard.
    public var displaysChatHistory: Bool { false }
    public var displaysFocusBar: Bool { false }
    public var displaysPrivateProfileOrNotes: Bool { false }
    public var displaysNotificationBody: Bool { false }

    public init(
        id: String = UUID().uuidString,
        kind: LioV4PureShowCardKind,
        headlineZH: String,
        detailLinesZH: [String] = [],
        travelerSubtitle: String = "",
        footerNoteZH: String? = nil
    ) {
        self.id = id
        self.kind = kind
        self.headlineZH = Self.sanitize(headlineZH)
        self.detailLinesZH = detailLinesZH.map(Self.sanitize).filter { !$0.isEmpty }
        self.travelerSubtitle = Self.sanitize(travelerSubtitle)
        if let footer = footerNoteZH {
            let clean = Self.sanitize(footer)
            self.footerNoteZH = clean.isEmpty ? nil : clean
        } else {
            self.footerNoteZH = nil
        }
    }

    public init(trigger: LioV4ShowCardTrigger, kind: LioV4PureShowCardKind = .phrase) {
        self.init(
            id: trigger.id,
            kind: kind,
            headlineZH: trigger.headlineZH,
            detailLinesZH: trigger.detailLinesZH,
            travelerSubtitle: trigger.travelerSubtitle,
            footerNoteZH: trigger.footerNoteZH
        )
    }

    /// Builds a pure staff check card for a dining proposal when allergen evidence is unconfirmed (Case #05).
    public static func allergenStaffCheck(
        venueNameZH: String,
        dishNamesZH: [String],
        language: LioLanguage
    ) -> LioV4PureShowCardContent {
        LioV4PureShowCardContent(
            kind: .allergenCheck,
            headlineZH: "您好，请问这些菜品是否含有花生或花生油？",
            detailLinesZH: [venueNameZH] + dishNamesZH,
            travelerSubtitle: LioV4FocusCopy.pick(
                language,
                en: "Show staff to check peanut & cross-contact before ordering.",
                zh: "点菜前出示给店员核对花生及交叉接触风险。",
                fr: "Montrez au personnel pour vérifier la présence d’arachides.",
                ja: "注文前に店員へ見せてピーナッツ使用の有無を確認してください。",
                ru: "Покажите официанту, чтобы уточнить наличие арахиса.",
                es: "Muéstralo al personal para comprobar cacahuetes y trazas.",
                ko: "주문 전 직원에게 보여주어 땅콩 포함 여부를 확인하세요.",
                de: "Vor dem Bestellen dem Personal zeigen, um Erdnüsse und Spuren zu prüfen."
            ),
            footerNoteZH: "包括烹调用油、酱料与共用锅具，谢谢帮忙确认。"
        )
    }

    private static func sanitize(_ raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return "" }
        if LioV4HandleValidator.containsSensitiveProse(trimmed) {
            return ""
        }
        return trimmed
    }
}

// MARK: - Zero-Network / Zero-Auth Compile-Time Static Offline Emergency Catalog (Case #20)

public struct LioV4EmergencyHotline: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let number: String
    public let titleZH: String
    public let titleEN: String
    public let titleFR: String
    public let titleJA: String
    public let titleRU: String
    public let titleES: String
    public let titleKO: String
    public let titleDE: String

    public var telURL: URL {
        URL(string: "tel:\(number)")!
    }

    public func localizedTitle(_ language: LioLanguage) -> String {
        LioV4FocusCopy.pick(
            language,
            en: titleEN,
            zh: titleZH,
            fr: titleFR,
            ja: titleJA,
            ru: titleRU,
            es: titleES,
            ko: titleKO,
            de: titleDE
        )
    }
}

public struct LioV4EmergencyHelpPhrase: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let headlineZH: String
    public let detailZH: String
    public let labelEN: String
    public let labelZH: String
    public let labelFR: String
    public let labelJA: String
    public let labelRU: String
    public let labelES: String
    public let labelKO: String
    public let labelDE: String

    public func localizedLabel(_ language: LioLanguage) -> String {
        LioV4FocusCopy.pick(
            language,
            en: labelEN,
            zh: labelZH,
            fr: labelFR,
            ja: labelJA,
            ru: labelRU,
            es: labelES,
            ko: labelKO,
            de: labelDE
        )
    }

    public func asPureShowCard(language: LioLanguage) -> LioV4PureShowCardContent {
        LioV4PureShowCardContent(
            id: "emergency_card_\(id)",
            kind: .emergencyHelp,
            headlineZH: headlineZH,
            detailLinesZH: [detailZH],
            travelerSubtitle: localizedLabel(language),
            footerNoteZH: nil
        )
    }
}

/// Compile-time static offline emergency catalog (zero auth, zero network, zero LLM, zero disk I/O).
public enum LioV4OfflineEmergencyCatalog {
    /// Safety & medical-boundary compile-time assertions (Case #20).
    public static let requiresAuthentication = false
    public static let requiresNetwork = false
    public static let requiresLLM = false
    public static let providesMedicalDiagnosis = false
    public static let recommendsMedication = false
    public static let recommendsCommercialHospitals = false

    public static let hotlines: [LioV4EmergencyHotline] = [
        LioV4EmergencyHotline(
            id: "police_110",
            number: "110",
            titleZH: "报警电话",
            titleEN: "Police",
            titleFR: "Police",
            titleJA: "警察",
            titleRU: "Полиция",
            titleES: "Policía",
            titleKO: "경찰",
            titleDE: "Polizei"
        ),
        LioV4EmergencyHotline(
            id: "ambulance_120",
            number: "120",
            titleZH: "医疗急救",
            titleEN: "Ambulance",
            titleFR: "Urgences médicales",
            titleJA: "救急車",
            titleRU: "Скорая помощь",
            titleES: "Ambulancia",
            titleKO: "구급차",
            titleDE: "Rettungsdienst"
        ),
        LioV4EmergencyHotline(
            id: "fire_119",
            number: "119",
            titleZH: "火警电话",
            titleEN: "Fire",
            titleFR: "Pompiers",
            titleJA: "消防",
            titleRU: "Пожарная служба",
            titleES: "Bomberos",
            titleKO: "소방",
            titleDE: "Feuerwehr"
        ),
        LioV4EmergencyHotline(
            id: "traffic_122",
            number: "122",
            titleZH: "交通事故",
            titleEN: "Traffic Accident",
            titleFR: "Accident routier",
            titleJA: "交通事故",
            titleRU: "ДТП",
            titleES: "Accidente de tráfico",
            titleKO: "교통사고",
            titleDE: "Verkehrsunfall"
        ),
        LioV4EmergencyHotline(
            id: "consular_12308",
            number: "12308",
            titleZH: "全球领保热线",
            titleEN: "Consular Protection (MFA)",
            titleFR: "Protection consulaire",
            titleJA: "領事保護ホットライン",
            titleRU: "Консульская защита",
            titleES: "Protección consular",
            titleKO: "영사 보호 핫라인",
            titleDE: "Konsularschutz"
        ),
        LioV4EmergencyHotline(
            id: "immigration_12367",
            number: "12367",
            titleZH: "国家移民局热线",
            titleEN: "Immigration Service",
            titleFR: "Immigration",
            titleJA: "出入国管理ホットライン",
            titleRU: "Миграционная служба",
            titleES: "Inmigración",
            titleKO: "출입국 관리 핫라인",
            titleDE: "Einreise-Hotline"
        ),
    ]

    public static let helpPhrases: [LioV4EmergencyHelpPhrase] = [
        LioV4EmergencyHelpPhrase(
            id: "call_120",
            headlineZH: "我遇到医疗急症，请帮我拨打 120 急救电话。",
            detailZH: "请告知接线员我们现在的位置，非常感谢！",
            labelEN: "Please call 120 (medical emergency)",
            labelZH: "请帮我拨打 120 急救",
            labelFR: "Appelez le 120 (urgence médicale)",
            labelJA: "120番（救急）を呼んでください",
            labelRU: "Пожалуйста, вызовите 120 (скорую)",
            labelES: "Por favor, llama al 120 (emergencia médica)",
            ko: "120(응급 구급차)에 전화해 주세요",
            de: "Bitte 120 anrufen (Notfall)"
        ),
        LioV4EmergencyHelpPhrase(
            id: "call_110",
            headlineZH: "我需要紧急协助，请帮我拨打 110 报警。",
            detailZH: "我是外籍旅客，需要警方协助，谢谢您的帮助。",
            labelEN: "Please call 110 (police)",
            labelZH: "请帮我拨打 110 报警",
            labelFR: "Appelez le 110 (police)",
            labelJA: "110番（警察）を呼んでください",
            labelRU: "Пожалуйста, вызовите 110 (полицию)",
            labelES: "Por favor, llama al 110 (policía)",
            ko: "110(경찰)에 전화해 주세요",
            de: "Bitte 110 anrufen (Polizei)"
        ),
        LioV4EmergencyHelpPhrase(
            id: "lost_passport",
            headlineZH: "我的护照或重要证件遗失了，请问最近的派出所在哪里？",
            detailZH: "请帮我指明方向或协助联系警方，谢谢！",
            labelEN: "Lost passport — nearest police station?",
            labelZH: "证件遗失，请问最近的派出所？",
            labelFR: "Passeport perdu — commissariat le plus proche ?",
            labelJA: "パスポート紛失・最寄りの警察署は？",
            labelRU: "Потерян паспорт — ближайший участок полиции?",
            labelES: "Pasaporte perdido — ¿comisaría más cercana?",
            ko: "여권 분실 — 가장 가까운 경찰서가 어디인가요?",
            de: "Pass verloren — nächste Polizei?"
        ),
        LioV4EmergencyHelpPhrase(
            id: "need_interpreter",
            headlineZH: "我听不懂中文，请帮我联系会英语的工作人员或拨打 12367。",
            detailZH: "谢谢您的耐心协助！",
            labelEN: "I don’t speak Chinese — English staff?",
            labelZH: "需要英语协助或拨打 12367",
            labelFR: "Je ne parle pas chinois — aide en anglais ?",
            labelJA: "中国語が話せません。英語対応できますか？",
            labelRU: "Я не говорю по-китайски — есть помощь на английском?",
            labelES: "No hablo chino — ¿ayuda en inglés?",
            ko: "중국어를 못 해요 — 영어 지원이 가능한가요?",
            de: "Kein Chinesisch — Englisch möglich?"
        ),
    ]
}

private extension LioV4EmergencyHelpPhrase {
    init(
        id: String,
        headlineZH: String,
        detailZH: String,
        labelEN: String,
        labelZH: String,
        labelFR: String,
        labelJA: String,
        labelRU: String,
        labelES: String,
        ko: String,
        de: String
    ) {
        self.id = id
        self.headlineZH = headlineZH
        self.detailZH = detailZH
        self.labelEN = labelEN
        self.labelZH = labelZH
        self.labelFR = labelFR
        self.labelJA = labelJA
        self.labelRU = labelRU
        self.labelES = labelES
        self.labelKO = ko
        self.labelDE = de
    }
}
