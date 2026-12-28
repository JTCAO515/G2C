import Foundation

/// Eight-language labels and official-policy disclaimers for Arrival Mode & entry rules (cross-platform testable).
enum LioArrivalCopy {
    static func progress(_ done: Int, of total: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: "\(done) of \(total) done"
        case .chinese: "已完成 \(done)/\(total)"
        case .french: "\(done) sur \(total) terminées"
        case .japanese: "\(total) 件中 \(done) 件完了"
        case .russian: "Выполнено \(done) из \(total)"
        case .spanish: "\(done) de \(total) completados"
        case .korean: "\(total)개 중 \(done)개 완료"
        case .german: "\(done) von \(total) erledigt"
        }
    }

    static func done(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Done", zh: "已完成", fr: "Terminé", ja: "完了", ru: "Готово", es: "Completado", ko: "완료", de: "Erledigt")
    }

    static func notDone(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Not done", zh: "未完成", fr: "Non terminé", ja: "未完了", ru: "Не выполнено", es: "Pendiente", ko: "미완료", de: "Offen")
    }

    static func passport(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Passport", zh: "护照国籍", fr: "Passeport", ja: "パスポート国籍", ru: "Паспорт", es: "Pasaporte", ko: "여권 국적", de: "Reisepass")
    }

    static func choose(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Choose", zh: "请选择", fr: "Choisir", ja: "選択", ru: "Выбрать", es: "Elegir", ko: "선택", de: "Auswählen")
    }

    static func otherPassport(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Other", zh: "其他国籍", fr: "Autre", ja: "その他の国籍", ru: "Другое гражданство", es: "Otro", ko: "기타 국적", de: "Andere")
    }

    static func arrivalDay(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Arrival day", zh: "入境日期", fr: "Date d'arrivée", ja: "入国日", ru: "Дата прибытия", es: "Fecha de llegada", ko: "입국일", de: "Einreisetag")
    }

    static func daysInChina(_ days: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Days in China: \(days)"
        case .chinese: "在华停留：\(days) 天"
        case .french: "Jours en Chine : \(days)"
        case .japanese: "中国滞在日数：\(days) 日"
        case .russian: "Дней в Китае: \(days)"
        case .spanish: "Días en China: \(days)"
        case .korean: "중국 체류 일수: \(days)일"
        case .german: "Tage in China: \(days)"
        }
    }

    static func onwardThirdCountry(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Flying on to a third country or region (not back where you came from)",
            zh: "离境后前往第三国（地区），不是返回出发地",
            fr: "Vol vers un pays ou une région tiers (et non retour au point de départ)",
            ja: "第三国・地域へ出国する（出発地へ戻らない）",
            ru: "Вылет в третью страну или регион (не обратно в страну вылета)",
            es: "Vuelo posterior a un tercer país o región (sin regresar al origen)",
            ko: "제3국 또는 지역으로 출국(출발지로 돌아가지 않음)",
            de: "Weiterflug in ein Drittland oder eine andere Region (nicht zurück zum Abflugort)"
        )
    }

    static func arrivalCard(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "Arrival card", zh: "入境卡", fr: "Carte d'arrivée", ja: "入国カード", ru: "Карта прибытия", es: "Tarjeta de llegada", ko: "입국신고서", de: "Einreisekarte")
    }

    static func fillOnNIA(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Fill it in on the official NIA page",
            zh: "去国家移民管理局官方页面填写",
            fr: "Remplir sur la page officielle de la NIA",
            ja: "国家移民管理局の公式ページで入力する",
            ru: "Заполнить на официальной странице NIA",
            es: "Rellenar en la página oficial de la NIA",
            ko: "국가이민관리국(NIA) 공식 페이지에서 작성",
            de: "Auf der offiziellen NIA-Seite ausfüllen"
        )
    }

    static func officialNoticeAlwaysWins(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Rules change. The official notice always wins.",
            zh: "政策会调整，一切以官方为准。",
            fr: "Les règles peuvent changer. L'avis officiel prévaut toujours.",
            ja: "制度は変更されることがあります。常に公式発表が優先されます。",
            ru: "Правила могут меняться. Официальное уведомление всегда имеет приоритет.",
            es: "Las normas cambian. El aviso oficial siempre prevalece.",
            ko: "규정은 변경될 수 있으며 항상 공식 공지가 우선해요.",
            de: "Regeln können sich ändern. Maßgeblich ist immer die offizielle Bekanntmachung."
        )
    }

    static func headlineVisaFree(maxDays: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Visa-free entry, up to \(maxDays) days"
        case .chinese: "可免签入境，最多停留 \(maxDays) 天"
        case .french: "Entrée sans visa, jusqu'à \(maxDays) jours"
        case .japanese: "ビザなし入国可（最長 \(maxDays) 日）"
        case .russian: "Безвизовый въезд, до \(LioVisaStayCopy.russianDaysGenitive(maxDays))"
        case .spanish: "Entrada sin visado, hasta \(maxDays) días"
        case .korean: "무비자 입국 가능(최대 \(maxDays)일)"
        case .german: "Visumfreie Einreise, bis zu \(maxDays) \(maxDays == 1 ? "Tag" : "Tage")"
        }
    }

    static func headlineTransit(maxDays: Int, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Visa-free transit, up to \(maxDays) days"
        case .chinese: "可过境免签，最多停留 \(maxDays) 天"
        case .french: "Transit sans visa, jusqu'à \(maxDays) jours"
        case .japanese: "トランジットビザ免除（最長 \(maxDays) 日）"
        case .russian: "Безвизовый транзит, до \(LioVisaStayCopy.russianDaysGenitive(maxDays))"
        case .spanish: "Tránsito sin visado, hasta \(maxDays) días"
        case .korean: "환승 무비자 가능(최대 \(maxDays)일)"
        case .german: "Visumfreier Transit, bis zu \(maxDays) \(maxDays == 1 ? "Tag" : "Tage")"
        }
    }

    static func headlineVisaRequired(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Not covered by these visa-free rules",
            zh: "不在这些免签政策范围内",
            fr: "Non couvert par ces règles d'exemption de visa",
            ja: "これらのビザ免除制度の対象外です",
            ru: "Не подпадает под эти правила безвизового въезда",
            es: "No cubierto por estas normas de exención de visado",
            ko: "이 무비자 규정에 해당하지 않아요",
            de: "Nicht von diesen visumfreien Regeln abgedeckt"
        )
    }

    static func headlineCheckOfficial(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Check the official sources",
            zh: "请以官方为准",
            fr: "Vérifiez les sources officielles",
            ja: "公式情報をご確認ください",
            ru: "Проверьте официальные источники",
            es: "Consulta las fuentes oficiales",
            ko: "공식 안내를 확인하세요",
            de: "Offizielle Quellen prüfen"
        )
    }

    static func policyValidUntil(_ until: LioArrivalDay, _ l: LioLanguage) -> String {
        switch l {
        case .english: "This policy is published until \(until), 24:00 Beijing time."
        case .chinese: "该政策公布的截止时间为 \(until) 北京时间 24 时。"
        case .french: "Cette mesure est publiée jusqu'au \(until) à 24 h 00 (heure de Pékin)."
        case .japanese: "この制度の公表期限は \(until) 北京時間 24:00 までです。"
        case .russian: "Эта мера действует согласно публикации до \(until), 24:00 по пекинскому времени."
        case .spanish: "Esta política está publicada hasta el \(until) a las 24:00, hora de Pekín."
        case .korean: "이 정책의 공고 종료일은 베이징 시간 \(until) 24:00까지예요."
        case .german: "Diese Regelung gilt laut Veröffentlichung bis \(until), 24:00 Uhr Pekinger Zeit."
        }
    }

    static func visaRequiredDetail(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "By the official notices we checked, your trip is outside these visa-free rules, so you usually need a visa before you travel. Regional policies, such as Hainan's, are not included here.",
            zh: "按我们核对过的官方通知，你的行程不在这些免签政策范围内，通常需要提前办理签证。海南等区域性政策未纳入。",
            fr: "Selon les avis officiels vérifiés, votre voyage ne relève pas de ces règles d'exemption : un visa préalable est généralement requis. Les règles régionales (comme Hainan) ne sont pas incluses ici.",
            ja: "確認済みの公式発表に基づくと、この行程はこれらのビザ免除の対象外のため、通常は渡航前にビザが必要です。海南など地域限定制度は含まれていません。",
            ru: "По проверенным официальным уведомлениям ваша поездка не подпадает под эти правила, поэтому обычно требуется виза заранее. Региональные правила (например, Хайнань) здесь не учитываются.",
            es: "Según los avisos oficiales comprobados, tu viaje queda fuera de estas normas y normalmente requiere visado previo. Las políticas regionales (como Hainan) no se incluyen aquí.",
            ko: "확인된 공식 공지에 따르면 이 일정은 해당 무비자 규정에 포함되지 않으므로 보통 출발 전 비자가 필요해요. 하이난 등 지역별 정책은 포함되어 있지 않아요.",
            de: "Nach den von uns geprüften offiziellen Hinweisen fällt deine Reise nicht unter diese visumfreien Regeln; in der Regel brauchst du vorab ein Visum. Regionale Sonderregeln (z. B. Hainan) sind hier nicht enthalten."
        )
    }

    static func reasonText(_ reason: LioArrivalDecision.Reason, _ l: LioLanguage) -> String {
        switch reason {
        case .notCovered:
            LioShowCardI18n.text(
                l,
                en: "We have not checked the rules for this passport yet.",
                zh: "这个国籍的规则我们还没有核对。",
                fr: "Nous n'avons pas encore vérifié les règles pour ce passeport.",
                ja: "このパスポート国籍の制度はまだ確認していません。",
                ru: "Мы ещё не проверили правила для этого паспорта.",
                es: "Aún no hemos comprobado las normas para este pasaporte.",
                ko: "이 여권 국적의 규정은 아직 확인하지 않았어요.",
                de: "Die Regeln für diesen Reisepass haben wir noch nicht geprüft."
            )
        case .notVerified:
            LioShowCardI18n.text(
                l,
                en: "We have not yet confirmed an official notice for visa-free entry with this passport. Visa-free transit may apply if you fly on to a third country.",
                zh: "我们还没有核对到这个国籍直接免签的官方通知。如果离境后前往第三国（地区），可能适用过境免签。",
                fr: "Nous n'avons pas encore confirmé d'avis officiel d'exemption directe pour ce passeport. Le transit sans visa peut s'appliquer en cas de vol vers un pays tiers.",
                ja: "この国籍の直接ビザ免除に関する公式発表は未確認です。第三国・地域へ出国する場合はトランジットビザ免除の対象となる可能性があります。",
                ru: "Мы ещё не подтвердили официальное уведомление о прямом безвизовом въезде для этого паспорта. При вылете в третью страну может действовать безвизовый транзит.",
                es: "Aún no hemos confirmado un aviso oficial de entrada directa sin visado para este pasaporte. Puede aplicarse el tránsito sin visado si vuelas a un tercer país.",
                ko: "이 국적의 직접 무비자 입국에 대한 공식 공지는 아직 확인되지 않았어요. 제3국으로 출국하는 경우 환승 무비자가 적용될 수 있어요.",
                de: "Für diesen Pass liegt uns noch keine geprüfte offizielle Mitteilung zur direkten visumfreien Einreise vor. Bei Weiterflug in ein Drittland gilt eventuell visumfreier Transit."
            )
        case .policyEnded:
            LioShowCardI18n.text(
                l,
                en: "The published end date of the visa-free policy is before your arrival.",
                zh: "免签政策公布的截止日期早于你的入境日期。",
                fr: "La date de fin publiée pour l'exemption de visa est antérieure à votre arrivée.",
                ja: "ビザ免除制度の公表終了日が入国日より前です。",
                ru: "Опубликованная дата окончания безвизовой меры наступает раньше вашего прибытия.",
                es: "La fecha de finalización publicada de la exención de visado es anterior a tu llegada.",
                ko: "무비자 정책의 공고 종료일이 입국일보다 이전이에요.",
                de: "Das veröffentlichte Enddatum der Visumfreiheit liegt vor deiner Einreise."
            )
        case .policyMayEndDuringTrip:
            LioShowCardI18n.text(
                l,
                en: "Your trip runs past the published end date of the visa-free policy.",
                zh: "你的行程跨过了免签政策公布的截止日期。",
                fr: "Votre séjour dépasse la date de fin publiée pour l'exemption de visa.",
                ja: "滞在期間がビザ免除制度の公表終了日をまたいでいます。",
                ru: "Ваша поездка выходит за опубликованную дату окончания безвизовой меры.",
                es: "Tu estancia supera la fecha de finalización publicada de la exención de visado.",
                ko: "체류 일정이 무비자 정책의 공고 종료일을 지나가요.",
                de: "Deine Reise dauert länger als das veröffentlichte Enddatum der Visumfreiheit."
            )
        case .stayAtLimit:
            LioShowCardI18n.text(
                l,
                en: "Your stay is one day over the limit as we count it (arrival and departure days included). Some official notices count from 00:00 the day after arrival, so check the official notice for your dates.",
                zh: "按我们的算法（入境和离境当天都算），你的停留比上限多一天。部分官方通知从入境次日零时起算，请按官方通知核对你的日期。",
                fr: "Selon notre décompte (jours d'arrivée et de départ inclus), votre séjour dépasse la limite d'un jour. Certains avis officiels comptent à partir de 00 h 00 le lendemain : vérifiez vos dates sur l'avis officiel.",
                ja: "当アプリの計算（入国日・出国日を含む）では上限を1日超えています。公式発表によっては入国翌日 00:00 から起算する場合があるため、公式案内で日程をご確認ください。",
                ru: "По нашему расчёту (включая дни въезда и выезда) срок превышает лимит на один день. Некоторые официальные правила считают с 00:00 следующего дня — сверьте даты по официальному уведомлению.",
                es: "Según nuestro cálculo (incluidos llegada y salida), tu estancia supera el límite por un día. Algunos avisos oficiales cuentan desde las 00:00 del día siguiente: comprueba tus fechas en el aviso oficial.",
                ko: "당사 계산(입국일과 출국일 포함) 기준 체류 기간이 상한보다 하루 초과해요. 일부 공식 공지는 입국 다음 날 00:00부터 계산하므로 공식 공지에서 일정을 확인하세요.",
                de: "Nach unserer Zählung (einschließlich An- und Abreisetag) liegt dein Aufenthalt einen Tag über dem Limit. Manche offiziellen Hinweise zählen ab 00:00 Uhr am Folgetag — prüfe deine Daten in der offiziellen Mitteilung."
            )
        case .overdueForReview:
            LioShowCardI18n.text(
                l,
                en: "These rules are due for a recheck, so we are not giving an answer from them.",
                zh: "这些规则已过核对期，暂不据此给出结论。",
                fr: "Ces règles doivent être revérifiées ; nous n'affichons donc pas de conclusion à partir d'elles.",
                ja: "これらの制度は再確認時期を過ぎているため、これに基づく判定は表示しません。",
                ru: "Эти правила требуют повторной проверки, поэтому мы не делаем выводов на их основе.",
                es: "Estas normas requieren una nueva revisión, por lo que no mostramos una conclusión basada en ellas.",
                ko: "이 규정들은 재확인 기한이 지나 이를 바탕으로 안내하지 않아요.",
                de: "Diese Regeln müssen neu geprüft werden, daher zeigen wir daraus kein Ergebnis an."
            )
        }
    }

    static func officialSourcesChecked(_ date: LioArrivalDay, _ l: LioLanguage) -> String {
        switch l {
        case .english: "Official sources · checked \(date)"
        case .chinese: "官方来源 · 核对于 \(date)"
        case .french: "Sources officielles · vérifié le \(date)"
        case .japanese: "公式情報源 · \(date) 確認"
        case .russian: "Официальные источники · проверено \(date)"
        case .spanish: "Fuentes oficiales · comprobado \(date)"
        case .korean: "공식 출처 · \(date) 확인"
        case .german: "Offizielle Quellen · geprüft am \(date)"
        }
    }

    static func myHotel(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "My hotel", zh: "我的酒店", fr: "Mon hôtel", ja: "マイホテル", ru: "Мой отель", es: "Mi hotel", ko: "내 호텔", de: "Mein Hotel")
    }

    static func fromYourTrip(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(l, en: "From your trip", zh: "来自你的行程", fr: "Issu de votre voyage", ja: "旅程から取得", ru: "Из вашей поездки", es: "De tu viaje", ko: "내 일정에서 가져옴", de: "Aus deiner Reise")
    }

    static func noHotelAddressYet(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "No hotel address in your trip yet. Type it in Chinese if you have it.",
            zh: "行程里还没有酒店地址。有中文名称和地址的话，可以填在这里。",
            fr: "Aucune adresse d'hôtel dans votre voyage pour le moment. Saisissez-la en chinois si vous l'avez.",
            ja: "旅程にホテルの住所がまだありません。中国語名や住所があればここに入力してください。",
            ru: "В поездке пока нет адреса отеля. Если он у вас есть, введите его на китайском.",
            es: "Aún no hay dirección de hotel en tu viaje. Escríbela en chino si la tienes.",
            ko: "일정에 아직 호텔 주소가 없어요. 중국어 이름과 주소가 있다면 여기에 입력하세요.",
            de: "Noch keine Hoteladresse in deiner Reise. Gib sie auf Chinesisch ein, falls du sie hast."
        )
    }

    static func hotelNameInChinese(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Hotel name in Chinese",
            zh: "酒店中文名",
            fr: "Nom de l'hôtel en chinois",
            ja: "ホテルの中国語名",
            ru: "Название отеля на китайском",
            es: "Nombre del hotel en chino",
            ko: "호텔 중국어 이름",
            de: "Hotelname auf Chinesisch"
        )
    }

    static func addressInChineseOptional(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Address in Chinese (optional)",
            zh: "中文地址（可不填）",
            fr: "Adresse en chinois (facultatif)",
            ja: "中国語の住所（任意）",
            ru: "Адрес на китайском (необязательно)",
            es: "Dirección en chino (opcional)",
            ko: "중국어 주소(선택)",
            de: "Adresse auf Chinesisch (optional)"
        )
    }

    static func showTheDriver(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Show the driver",
            zh: "给司机看",
            fr: "Montrer au chauffeur",
            ja: "運転手に見せる",
            ru: "Показать водителю",
            es: "Mostrar al conductor",
            ko: "기사님께 보여주기",
            de: "Dem Fahrer zeigen"
        )
    }

    static func findItAndOpenDiDi(_ l: LioLanguage) -> String {
        LioShowCardI18n.text(
            l,
            en: "Find it and open DiDi",
            zh: "搜地点，用滴滴打车",
            fr: "Chercher le lieu et ouvrir DiDi",
            ja: "場所を探して DiDi を開く",
            ru: "Найти место и открыть DiDi",
            es: "Buscar el lugar y abrir DiDi",
            ko: "장소 검색 후 DiDi 열기",
            de: "Suchen und DiDi öffnen"
        )
    }
}

#if os(iOS)
import SwiftUI

/// Arrival mode: the first hours in China as a checklist. Every step opens the tool that does it and can be ticked.
/// Shown only when `G2CArrivalModeEnabled` is YES (see `LioArrivalFeature`).
struct LioArrivalView: View {
    let language: LioLanguage
    /// The trip's stays, if there is a trip; the taxi step uses the first matched address.
    var hotels: [LioRichItinerary.Hotel] = []
    /// The trip's first day, if known; otherwise today.
    var arrival: LioArrivalDay?
    var rules: LioArrivalRules? = try? LioArrivalRules.bundled()
    @AppStorage(LioArrivalProgress.storageKey) private var storedProgress = ""
    /// Back to Hotel's store when that tool is on (#1741); the taxi step goes to "my hotel" when one is saved.
    @Environment(\.lioReturnHotelStore) private var returnHotelStore
    /// P0: active trip/city/date context so Arrival Mode taxi never auto-fills a cross-city or unbound hotel.
    @Environment(\.lioStayHotelContext) private var stayHotelContext

    private var progress: LioArrivalProgress { LioArrivalProgress(stored: storedProgress) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Text(LioArrivalCopy.progress(progress.doneCount, of: LioArrivalStep.allCases.count, language))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.arrival.progress")
                let resolvedHotel = LioArrivalHotel.destination(
                    myHotel: (try? returnHotelStore?.load()) ?? nil,
                    tripHotels: hotels
                )
                NavigationLink {
                    LioChinaReadyT72SurvivalView(
                        language: language,
                        hotelNameZH: resolvedHotel?.nameZH,
                        hotelAddressZH: resolvedHotel?.addressZH
                    )
                } label: {
                    HStack(spacing: LioTheme.Spacing.sm) {
                        Image(systemName: "shield.checkered")
                            .font(.body.weight(.semibold))
                            .foregroundStyle(LioTheme.vermilion)
                            .frame(width: 32, height: 32)
                            .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                            .accessibilityHidden(true)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(LioChinaReadyT72Copy.title(language))
                                .font(.headline)
                                .foregroundStyle(LioTheme.ink)
                            Text(LioChinaReadyT72Copy.landingPulseTitle(language))
                                .font(.footnote)
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                        .fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: 0)
                        Image(systemName: "chevron.right")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                            .accessibilityHidden(true)
                    }
                    .multilineTextAlignment(.leading)
                    .padding(LioTheme.Spacing.md)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.arrival.t72-survival-kit")
                ForEach(LioArrivalStep.allCases) { step in
                    LioArrivalStepRow(step: step, language: language, done: progress.isDone(step), toggle: {
                        var next = progress
                        next.toggle(step)
                        storedProgress = next.stored
                    }) {
                        destination(step)
                    }
                }
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.vertical, 18)
        }
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioNaming.arrivalDay.text(language))
        .navigationBarTitleDisplayMode(.inline)
    }

    @ViewBuilder private func destination(_ step: LioArrivalStep) -> some View {
        switch step {
        case .entry: LioArrivalEntryView(language: language, rules: rules, arrival: arrival?.pickerDate() ?? .now)
        case .payment: LioPaymentGuideView(language: language)
        case .internet: LioArrivalInternetView(language: language)
        case .transfer: LioArrivalTransferView(language: language)
        case .taxi:
            // P0: validate saved hotel against active trip/city/stay-window before auto-filling Arrival Mode taxi.
            LioArrivalTaxiView(
                language: language,
                tripHotel: LioArrivalHotel.confirmedDestination(
                    myHotel: (try? returnHotelStore?.load()) ?? nil,
                    context: stayHotelContext,
                    tripHotels: hotels
                )
            )
        case .emergency: LioLocalSupportView(language: language)
        }
    }
}

private extension LioArrivalStep {
    /// Leaving the airport and the taxi to the hotel belong to "getting around" (行).
    var isGettingAround: Bool { self == .transfer || self == .taxi }
}

private struct LioArrivalStepRow<Destination: View>: View {
    /// R1 (#2781): the icon tile grows with the text up to 44pt, so the glyph stays inside it at the largest sizes.
    @ScaledMetric(relativeTo: .body) var iconTile: CGFloat = 32
    let step: LioArrivalStep
    let language: LioLanguage
    let done: Bool
    let toggle: () -> Void
    @ViewBuilder let destination: () -> Destination

    var body: some View {
        HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
            Button(action: toggle) {
                Image(systemName: done ? "checkmark.circle.fill" : "circle")
                    .font(.title2)
                    .foregroundStyle(done ? LioTheme.jade : LioTheme.inkSecondary)
                    .frame(minWidth: 44, minHeight: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(step.title(language))
            .accessibilityValue(done ? LioArrivalCopy.done(language) : LioArrivalCopy.notDone(language))
            .accessibilityIdentifier(step.identifier + ".tick")

            NavigationLink(destination: destination) {
                HStack(spacing: LioTheme.Spacing.sm) {
                    Image(systemName: step.symbol)
                        .font(.body.weight(.semibold))
                        // The glyph and its tile stop growing at xxxLarge so the step titles keep the room.
                        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
                        // R1 §5.3 (#2781): getting-around steps are porcelain, the rest vermilion.
                        .foregroundStyle(step.isGettingAround ? LioTheme.porcelain : LioTheme.vermilion)
                        .frame(width: min(iconTile, 44), height: min(iconTile, 44))
                        .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        Text(step.title(language)).font(.headline).foregroundStyle(LioTheme.ink)
                            .strikethrough(done, color: LioTheme.inkSecondary)
                        Text(step.summary(language)).font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                    }
                    .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 0)
                    Image(systemName: "chevron.right").font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary).accessibilityHidden(true)
                }
                .multilineTextAlignment(.leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier(step.identifier)
        }
        .padding(.vertical, LioTheme.Spacing.sm)
        .padding(.trailing, LioTheme.Spacing.md)
        .padding(.leading, LioTheme.Spacing.xxs)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }
}

// MARK: - Step 1: entry rules and the official arrival card

struct LioArrivalEntryView: View {
    let language: LioLanguage
    let rules: LioArrivalRules?
    @LioNationalityBinding private var nationality
    @State private var otherNationality = false
    @State private var arrival: Date
    @State private var stayDays: Int
    @State private var onward: Bool

    /// The trip home page passes its own trip's days; the form still lets the traveller change them.
    init(language: LioLanguage, rules: LioArrivalRules?, arrival: Date, stayDays: Int = 7, onward: Bool = false) {
        self.language = language
        self.rules = rules
        _arrival = State(initialValue: arrival)
        _stayDays = State(initialValue: LioArrivalTrip.formStayDays(stayDays))
        _onward = State(initialValue: onward)
    }

    private static let other = "OTHER"

    private var selection: Binding<String> {
        Binding(get: {
            if otherNationality { return Self.other }
            return rules?.country(nationality) != nil ? nationality : (nationality.isEmpty ? "" : Self.other)
        }, set: { value in
            otherNationality = value == Self.other
            // The nationality is shared with Local Support's embassy card; "other" leaves that choice alone.
            if value != Self.other { nationality = value }
        })
    }

    private var trip: LioArrivalTrip {
        LioArrivalTrip(countryCode: selection.wrappedValue, arrival: LioArrivalDay(picked: arrival),
                       stayDays: stayDays, onwardToThirdCountry: onward)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                form
                if let rules, !selection.wrappedValue.isEmpty {
                    LioArrivalDecisionCard(language: language, rules: rules,
                                           decision: rules.evaluate(trip, today: LioArrivalDay(date: .now)))
                }
                arrivalCard
            }
            .padding(18)
        }
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioArrivalStep.entry.title(language))
        .navigationBarTitleDisplayMode(.inline)
    }

    private var form: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            LabeledContent(LioArrivalCopy.passport(language)) {
                Picker(LioArrivalCopy.passport(language), selection: selection) {
                    Text(LioArrivalCopy.choose(language)).tag("")
                    ForEach(rules?.countries ?? [], id: \.code) { country in
                        Text(country.name.text(language)).tag(country.code)
                    }
                    Text(LioArrivalCopy.otherPassport(language)).tag(Self.other)
                }
                .labelsHidden()
                .accessibilityIdentifier("lio.arrival.nationality")
            }
            DatePicker(LioArrivalCopy.arrivalDay(language), selection: $arrival, displayedComponents: .date)
                .environment(\.locale, language.locale)
                .accessibilityIdentifier("lio.arrival.date")
            Stepper(value: $stayDays, in: LioArrivalTrip.formStayRange) {
                Text(LioArrivalCopy.daysInChina(stayDays, language))
            }
            .accessibilityIdentifier("lio.arrival.days")
            Toggle(LioArrivalCopy.onwardThirdCountry(language), isOn: $onward)
                .accessibilityIdentifier("lio.arrival.onward")
        }
        .foregroundStyle(LioTheme.ink)
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var arrivalCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(LioArrivalCopy.arrivalCard(language)).font(.headline)
            if let notice = rules?.arrivalCard {
                Text(notice.summary.text(language)).font(.subheadline)
                    .fixedSize(horizontal: false, vertical: true)
            }
            // The only link this step opens for the card: fixed in code to the NIA page (LioArrivalCard).
            Link(destination: LioArrivalCard.officialURL) {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Label(LioArrivalCopy.fillOnNIA(language),
                          systemImage: "arrow.up.right.square")
                        .font(.body.weight(.semibold))
                    Text(LioArrivalCard.officialURL.host ?? "").font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                }
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .lioExternalLink()
            .accessibilityIdentifier("lio.arrival.card.official")
            if let notice = rules?.arrivalCard {
                LioArrivalSources(language: language, sources: notice.sources, checkedAt: notice.checkedAt)
            }
        }
        .foregroundStyle(LioTheme.ink)
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }
}

private struct LioArrivalDecisionCard: View {
    let language: LioLanguage
    let rules: LioArrivalRules
    let decision: LioArrivalDecision

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Label(headline, systemImage: symbol)
                .font(.headline)
                .foregroundStyle(tint)
                .accessibilityIdentifier("lio.arrival.decision")
            ForEach(details, id: \.self) { line in
                Text(line).font(.subheadline).fixedSize(horizontal: false, vertical: true)
            }
            Text(LioArrivalCopy.officialNoticeAlwaysWins(language))
                .font(.footnote.weight(.semibold))
            LioArrivalSources(language: language, sources: decision.sources, checkedAt: decision.checkedAt)
        }
        .foregroundStyle(LioTheme.ink)
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
    }

    private var symbol: String {
        switch decision.outcome {
        case .visaFree, .transit: "checkmark.seal"
        case .visaRequired: "doc.text"
        case .checkOfficial: "exclamationmark.triangle"
        }
    }

    private var tint: Color {
        switch decision.outcome {
        case .visaFree, .transit: LioTheme.jade
        case .visaRequired, .checkOfficial: LioTheme.vermilion
        }
    }

    private var headline: String {
        switch decision.outcome {
        case .visaFree(let policy):
            LioArrivalCopy.headlineVisaFree(maxDays: policy.maxStayDays, language)
        case .transit(let policy):
            LioArrivalCopy.headlineTransit(maxDays: policy.maxStayDays, language)
        case .visaRequired:
            LioArrivalCopy.headlineVisaRequired(language)
        case .checkOfficial:
            LioArrivalCopy.headlineCheckOfficial(language)
        }
    }

    private var details: [String] {
        switch decision.outcome {
        case .visaFree(let policy), .transit(let policy):
            var lines = [policy.summary.text(language), policy.notCovered.text(language)]
            if let until = policy.validUntil {
                lines.append(LioArrivalCopy.policyValidUntil(until, language))
            }
            return lines
        case .visaRequired:
            return [LioArrivalCopy.visaRequiredDetail(language)]
        case .checkOfficial(let reason):
            return [LioArrivalCopy.reasonText(reason, language)]
        }
    }
}

private struct LioArrivalSources: View {
    let language: LioLanguage
    let sources: [LioArrivalSource]
    let checkedAt: LioArrivalDay

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioArrivalCopy.officialSourcesChecked(checkedAt, language))
                .font(.footnote.weight(.semibold))
                .foregroundStyle(LioTheme.inkSecondary)
            // The loader accepts only official https links, so every source here can be opened as is.
            ForEach(sources, id: \.url) { source in
                Link(destination: source.url) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(source.publisher.text(language)).font(.footnote)
                        Text([source.url.host, source.published.map(\.description)].compactMap { $0 }
                            .joined(separator: " · "))
                            .font(.caption).foregroundStyle(LioTheme.inkSecondary)
                    }
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .multilineTextAlignment(.leading)
                    .contentShape(Rectangle())
                }
                .lioExternalLink()
            }
        }
        .accessibilityIdentifier("lio.arrival.sources")
    }
}

// MARK: - Step 3: getting online (guidance only)

private struct LioArrivalInternetView: View {
    let language: LioLanguage

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                ForEach(LioArrivalInternetOption.allCases) { option in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Label(option.title(language), systemImage: option.symbol).font(.headline)
                        Text(option.detail(language)).font(.subheadline).fixedSize(horizontal: false, vertical: true)
                    }
                    .foregroundStyle(LioTheme.ink)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(LioTheme.Spacing.md)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                }
                Text(LioArrivalInternetOption.footnote(language))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
            .padding(18)
        }
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioArrivalStep.internet.title(language))
        .navigationBarTitleDisplayMode(.inline)
    }
}

// MARK: - Step 4: leaving the airport (guidance only)

private struct LioArrivalTransferView: View {
    let language: LioLanguage

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                ForEach(LioArrivalTransferOption.allCases) { option in
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Label(option.title(language), systemImage: option.symbol).font(.headline)
                        Text(option.detail(language)).font(.subheadline).fixedSize(horizontal: false, vertical: true)
                    }
                    .foregroundStyle(LioTheme.ink)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(LioTheme.Spacing.md)
                    .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))
                    .accessibilityElement(children: .combine)
                    .accessibilityIdentifier("lio.arrival.transfer." + option.rawValue)
                }
                Text(LioArrivalTransferOption.footnote(language))
                    .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
            }
            .padding(18)
        }
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioArrivalStep.transfer.title(language))
        .navigationBarTitleDisplayMode(.inline)
    }
}

// MARK: - Step 5: taxi to the hotel

private struct LioArrivalTaxiView: View {
    let language: LioLanguage
    let tripHotel: LioArrivalHotel?
    @Environment(\.lioTaxiEntry) private var taxiEntry
    @State private var typedName = ""
    @State private var typedAddress = ""
    @State private var showingDriverCard = false

    private var hotel: LioArrivalHotel? { tripHotel ?? LioArrivalHotel(typedName: typedName, address: typedAddress) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                    if let tripHotel {
                        Text(tripHotel.source == .myHotel ? LioArrivalCopy.myHotel(language)
                                                          : LioArrivalCopy.fromYourTrip(language)).font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(tripHotel.nameZH).font(.title3.weight(.semibold))
                        if let address = tripHotel.addressZH { Text(address).font(.subheadline) }
                    } else {
                        Text(LioArrivalCopy.noHotelAddressYet(language))
                            .font(.subheadline).fixedSize(horizontal: false, vertical: true)
                        TextField(LioArrivalCopy.hotelNameInChinese(language), text: $typedName)
                            .textFieldStyle(.roundedBorder)
                            .accessibilityIdentifier("lio.arrival.hotel.name")
                        TextField(LioArrivalCopy.addressInChineseOptional(language), text: $typedAddress,
                                  axis: .vertical)
                            .textFieldStyle(.roundedBorder)
                            .accessibilityIdentifier("lio.arrival.hotel.address")
                    }
                }
                .foregroundStyle(LioTheme.ink)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(LioTheme.Spacing.md)
                .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card))

                Button { showingDriverCard = true } label: {
                    Label(LioArrivalCopy.showTheDriver(language), systemImage: "text.viewfinder")
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .disabled(hotel == nil)
                .accessibilityIdentifier("lio.arrival.driver")

                if let taxiEntry {
                    NavigationLink {
                        LioTaxiView(language: language, service: taxiEntry.service, tripPlaces: taxiEntry.tripPlaces,
                                    recentStore: taxiEntry.recentStore)
                    } label: {
                        Label(LioArrivalCopy.findItAndOpenDiDi(language), systemImage: "car.fill")
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(LioSecondaryButtonStyle())
                    .accessibilityIdentifier("lio.arrival.taxi")
                }
            }
            .padding(18)
        }
        .lioPageCanvas()
        .lioNavigationBarBackground()
        .navigationTitle(LioArrivalStep.taxi.title(language))
        .navigationBarTitleDisplayMode(.inline)
        .sheet(isPresented: $showingDriverCard) {
            if let hotel {
                LioDriverSign(language: language, nameZH: hotel.nameZH, nameEN: hotel.nameEN, addressZH: hotel.addressZH,
                              requestZH: hotel.driverRequestZH, identifierPrefix: "lio.arrival.driver")
            }
        }
    }
}

#if DEBUG
struct LioArrivalShotTaxi: View { let language: LioLanguage; var body: some View { LioArrivalTaxiView(language: language, tripHotel: LioArrivalHotel(hotels: LioArrivalPreview.hotels)) } }
enum LioArrivalPreview {
    static var requested: Bool { ProcessInfo.processInfo.arguments.contains("--lio-arrival-preview") }

    /// A made-up stay for previews only.
    static let hotels: [LioRichItinerary.Hotel] = [
        .init(id: "preview", place: .init(nameZH: "示例大酒店", nameEN: "Example Grand Hotel", address: "示例区示例路 8 号",
                                          matched: true, point: nil), note: nil),
    ]
}

#Preview("Checklist") {
    NavigationStack { LioArrivalView(language: .chinese, hotels: LioArrivalPreview.hotels) }
}

#Preview("Entry") {
    NavigationStack { LioArrivalEntryView(language: .english, rules: try? LioArrivalRules.bundled(), arrival: .now) }
}
#endif
#endif
