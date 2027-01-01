import Foundation

/// The wording of the consent pages, as approved in `docs/privacy/consent-screens.md` (#1961 / #3649).
/// Parameterized by `LioAIProcessingRegion` (dual-region SSOT: `cn-beijing` default & `ap-southeast-1` extension, zero DeepSeek).
/// A test checks every English and Chinese string here (for both regions) against `docs/privacy/consent-screens.md`.
enum LioConsentCopy {
    // Me → Privacy
    static func privacyTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Privacy",
            zh: "隐私",
            fr: "Confidentialité",
            ja: "プライバシー",
            ru: "Конфиденциальность",
            es: "Privacidad",
            ko: "개인정보",
            de: "Datenschutz"
        )
    }
    static func aiTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "AI processing",
            zh: "AI 处理",
            fr: "Traitement IA",
            ja: "AI 処理",
            ru: "Обработка ИИ",
            es: "Procesamiento con IA",
            ko: "AI 처리",
            de: "KI-Verarbeitung"
        )
    }
    static func aiOnDetail(_ l: LioLanguage, region: LioAIProcessingRegion = .defaultRegion) -> String {
        switch region {
        case .singaporeInternational:
            return l.pick(
                en: "On: your chats, translation content and the place names you look up are sent to Alibaba Cloud Model Studio (International) in Singapore for processing, excluding mainland China nodes.",
                zh: "已开启：你的对话、翻译内容和查到的地点名会发到新加坡的阿里云百炼国际站处理（不含中国内地节点）。",
                fr: "Activé : vos discussions, vos contenus de traduction et les noms de lieux recherchés sont envoyés à Alibaba Cloud Model Studio (International) à Singapour pour traitement, hors nœuds de Chine continentale.",
                ja: "オン：チャット内容、翻訳内容、調べた場所名は処理のためシンガポールの Alibaba Cloud Model Studio（国際版、中国本土ノードを除く）に送信されます。",
                ru: "Включено: ваши чаты, тексты для перевода и названия мест отправляются на обработку в Alibaba Cloud Model Studio (International) в Сингапуре (без узлов материкового Китая).",
                es: "Activado: tus chats, el contenido de traducción y los nombres de lugares que buscas se envían a Alibaba Cloud Model Studio (International) en Singapur para su procesamiento, sin nodos de China continental.",
                ko: "켜짐: 채팅, 번역 내용, 검색한 장소 이름이 처리를 위해 싱가포르의 Alibaba Cloud Model Studio(국제판, 중국 본토 노드 제외)로 전송됩니다.",
                de: "Ein: Deine Chats, Übersetzungsinhalte und nachgeschlagenen Ortsnamen werden zur Verarbeitung an Alibaba Cloud Model Studio (International) in Singapur gesendet (ohne Knoten auf dem chinesischen Festland)."
            )
        case .beijing:
            return l.pick(
                en: "On: your chats, translation content and the place names you look up are sent to Alibaba Cloud Model Studio in Beijing, mainland China, for processing.",
                zh: "已开启：你的对话、翻译内容和查到的地点名会发到中国北京的阿里云百炼节点处理。",
                fr: "Activé : vos discussions, vos contenus de traduction et les noms de lieux recherchés sont envoyés à Alibaba Cloud Model Studio à Pékin, en Chine continentale, pour traitement.",
                ja: "オン：チャット内容、翻訳内容、調べた場所名は処理のため中国本土・北京の Alibaba Cloud Model Studio に送信されます。",
                ru: "Включено: ваши чаты, тексты для перевода и названия мест отправляются на обработку в Alibaba Cloud Model Studio в Пекине (материковый Китай).",
                es: "Activado: tus chats, el contenido de traducción y los nombres de lugares que buscas se envían a Alibaba Cloud Model Studio en Pekín, China continental, para su procesamiento.",
                ko: "켜짐: 채팅, 번역 내용, 검색한 장소 이름이 처리를 위해 중국 본토 베이징의 Alibaba Cloud Model Studio로 전송됩니다.",
                de: "Ein: Deine Chats, Übersetzungsinhalte und nachgeschlagenen Ortsnamen werden zur Verarbeitung an Alibaba Cloud Model Studio in Peking, Festlandchina, gesendet."
            )
        }
    }
    static func aiOffDetail(_ l: LioLanguage) -> String {
        l.pick(
            en: "AI processing is off. You can turn it back on here.",
            zh: "已关闭 AI 处理，可在这里重新开启。",
            fr: "Le traitement IA est désactivé. Vous pouvez le réactiver ici.",
            ja: "AI 処理はオフです。ここから再びオンにできます。",
            ru: "Обработка ИИ выключена. Её можно снова включить здесь.",
            es: "El procesamiento con IA está desactivado. Puedes volver a activarlo aquí.",
            ko: "AI 처리가 꺼져 있습니다. 여기에서 다시 켤 수 있습니다.",
            de: "Die KI-Verarbeitung ist aus. Du kannst sie hier wieder einschalten."
        )
    }
    static func turnOffConfirm(_ l: LioLanguage, region: LioAIProcessingRegion = .defaultRegion) -> String {
        switch region {
        case .singaporeInternational:
            return l.pick(
                en: "Chat, trip planning, translation and the menu helper will stop, and no new content will be sent to Alibaba Cloud Model Studio in Singapore. Requests already sent cannot be recalled in transit, but we will help delete them as the law requires. Offline tools, saved items, SOS and everything else keep working; place names show in Chinese only.",
                zh: "关闭后，聊天、行程规划、翻译和点餐会停用，不再向新加坡的阿里云百炼国际站发送新的内容。已经发出的请求无法在传输途中召回，但我们会依法协助删除。离线工具、收藏、SOS 与其他功能照常使用，地点名只显示中文。",
                fr: "Le chat, la planification de voyage, la traduction et l’aide au menu s’arrêteront, et aucun nouveau contenu ne sera envoyé à Alibaba Cloud Model Studio à Singapour. Les envois déjà partis ne peuvent pas être rappelés en cours de transmission, mais nous vous aiderons à les supprimer conformément à la loi. Les outils hors ligne, les favoris, le SOS et tout le reste continuent de fonctionner ; les noms de lieux s’affichent uniquement en chinois.",
                ja: "チャット、旅行プラン作成、翻訳、メニュー補助は停止し、シンガポールの Alibaba Cloud Model Studio へ新しい内容は送信されなくなります。すでに送信された内容は通信途中で取り消せませんが、法令に従い削除をお手伝いします。オフラインツール、保存項目、SOS などその他の機能はそのまま使え、場所名は中国語のみで表示されます。",
                ru: "Чат, планирование поездки, перевод и помощник по меню остановятся, и новые данные больше не будут отправляться в Alibaba Cloud Model Studio в Сингапуре. Уже отправленные данные нельзя отозвать в пути, но мы поможем удалить их в соответствии с законом. Офлайн-инструменты, сохранённые места, SOS и остальные функции продолжат работать; названия мест будут отображаться только на китайском.",
                es: "El chat, la planificación de viajes, la traducción y la ayuda con el menú se detendrán, y no se enviará contenido nuevo a Alibaba Cloud Model Studio en Singapur. Los envíos ya realizados no pueden retirarse en tránsito, pero te ayudaremos a eliminarlos según la ley. Las herramientas sin conexión, los elementos guardados, el SOS y todo lo demás seguirán funcionando; los nombres de lugares se mostrarán solo en chino.",
                ko: "채팅, 여행 계획, 번역 및 메뉴 도우미가 중단되며 싱가포르의 Alibaba Cloud Model Studio로 새 내용이 전송되지 않습니다. 이미 전송된 내용은 전송 중에 회수할 수 없지만 법에 따라 삭제를 도와드립니다. 오프라인 도구, 저장 항목, SOS 등 다른 기능은 계속 사용할 수 있으며 장소 이름은 중국어로만 표시됩니다.",
                de: "Chat, Reiseplanung, Übersetzung und die Menühilfe werden angehalten, und es werden keine neuen Inhalte mehr an Alibaba Cloud Model Studio in Singapur gesendet. Bereits gesendete Übertragungen lassen sich unterwegs nicht zurückrufen, aber wir helfen dir im gesetzlichen Rahmen bei der Löschung. Offline-Tools, Gespeichertes, SOS und alles andere funktionieren weiter; Ortsnamen werden nur auf Chinesisch angezeigt."
            )
        case .beijing:
            return l.pick(
                en: "Chat, trip planning, translation and the menu helper will stop, and no new content will be sent to Alibaba Cloud Model Studio in Beijing. Requests already sent cannot be recalled in transit, but we will help delete them as the law requires. Offline tools, saved items, SOS and everything else keep working; place names show in Chinese only.",
                zh: "关闭后，聊天、行程规划、翻译和点餐会停用，不再向中国北京的阿里云百炼节点发送新的内容。已经发出的请求无法在传输途中召回，但我们会依法协助删除。离线工具、收藏、SOS 与其他功能照常使用，地点名只显示中文。",
                fr: "Le chat, la planification de voyage, la traduction et l’aide au menu s’arrêteront, et aucun nouveau contenu ne sera envoyé à Alibaba Cloud Model Studio à Pékin. Les envois déjà partis ne peuvent pas être rappelés en cours de transmission, mais nous vous aiderons à les supprimer conformément à la loi. Les outils hors ligne, les favoris, le SOS et tout le reste continuent de fonctionner ; les noms de lieux s’affichent uniquement en chinois.",
                ja: "チャット、旅行プラン作成、翻訳、メニュー補助は停止し、北京の Alibaba Cloud Model Studio へ新しい内容は送信されなくなります。すでに送信された内容は通信途中で取り消せませんが、法令に従い削除をお手伝いします。オフラインツール、保存項目、SOS などその他の機能はそのまま使え、場所名は中国語のみで表示されます。",
                ru: "Чат, планирование поездки, перевод и помощник по меню остановятся, и новые данные больше не будут отправляться в Alibaba Cloud Model Studio в Пекине. Уже отправленные данные нельзя отозвать в пути, но мы поможем удалить их в соответствии с законом. Офлайн-инструменты, сохранённые места, SOS и остальные функции продолжат работать; названия мест будут отображаться только на китайском.",
                es: "El chat, la planificación de viajes, la traducción y la ayuda con el menú se detendrán, y no se enviará contenido nuevo a Alibaba Cloud Model Studio en Pekín. Los envíos ya realizados no pueden retirarse en tránsito, pero te ayudaremos a eliminarlos según la ley. Las herramientas sin conexión, los elementos guardados, el SOS y todo lo demás seguirán funcionando; los nombres de lugares se mostrarán solo en chino.",
                ko: "채팅, 여행 계획, 번역 및 메뉴 도우미가 중단되며 베이징의 Alibaba Cloud Model Studio로 새 내용이 전송되지 않습니다. 이미 전송된 내용은 전송 중에 회수할 수 없지만 법에 따라 삭제를 도와드립니다. 오프라인 도구, 저장 항목, SOS 등 다른 기능은 계속 사용할 수 있으며 장소 이름은 중국어로만 표시됩니다.",
                de: "Chat, Reiseplanung, Übersetzung und die Menühilfe werden angehalten, und es werden keine neuen Inhalte mehr an Alibaba Cloud Model Studio in Peking gesendet. Bereits gesendete Übertragungen lassen sich unterwegs nicht zurückrufen, aber wir helfen dir im gesetzlichen Rahmen bei der Löschung. Offline-Tools, Gespeichertes, SOS und alles andere funktionieren weiter; Ortsnamen werden nur auf Chinesisch angezeigt."
            )
        }
    }
    static func turnOff(_ l: LioLanguage) -> String {
        l.pick(
            en: "Turn off AI processing",
            zh: "关闭 AI 处理",
            fr: "Désactiver le traitement IA",
            ja: "AI 処理をオフにする",
            ru: "Выключить обработку ИИ",
            es: "Desactivar procesamiento con IA",
            ko: "AI 처리 끄기",
            de: "KI-Verarbeitung ausschalten"
        )
    }
    static func cancel(_ l: LioLanguage) -> String {
        l.pick(
            en: "Cancel",
            zh: "取消",
            fr: "Annuler",
            ja: "キャンセル",
            ru: "Отмена",
            es: "Cancelar",
            ko: "취소",
            de: "Abbrechen"
        )
    }
    static func turnOnConfirm(_ l: LioLanguage, region: LioAIProcessingRegion = .defaultRegion) -> String {
        switch region {
        case .singaporeInternational:
            return l.pick(
                en: "Once on, your chats, trip content and translation content are sent to Alibaba Cloud Model Studio (International) in Singapore for processing, excluding mainland China nodes.",
                zh: "开启后，你的对话、行程和翻译内容会发到新加坡的阿里云百炼国际站处理（不含中国内地节点）。",
                fr: "Une fois activé, vos discussions, vos contenus de voyage et de traduction sont envoyés à Alibaba Cloud Model Studio (International) à Singapour pour traitement, hors nœuds de Chine continentale.",
                ja: "オンにすると、チャット内容、旅行内容、翻訳内容は処理のためシンガポールの Alibaba Cloud Model Studio（国際版、中国本土ノードを除く）に送信されます。",
                ru: "После включения ваши чаты, данные поездки и тексты для перевода будут отправляться на обработку в Alibaba Cloud Model Studio (International) в Сингапуре (без узлов материкового Китая).",
                es: "Al activarlo, tus chats, tu contenido de viaje y el de traducción se envían a Alibaba Cloud Model Studio (International) en Singapur para su procesamiento, sin nodos de China continental.",
                ko: "켜면 채팅, 여행 및 번역 내용이 처리를 위해 싱가포르의 Alibaba Cloud Model Studio(국제판, 중국 본토 노드 제외)로 전송됩니다.",
                de: "Nach dem Einschalten werden deine Chats, Reise- und Übersetzungsinhalte zur Verarbeitung an Alibaba Cloud Model Studio (International) in Singapur gesendet (ohne Knoten auf dem chinesischen Festland)."
            )
        case .beijing:
            return l.pick(
                en: "Once on, your chats, trip content and translation content are sent to Alibaba Cloud Model Studio in Beijing, mainland China, for processing.",
                zh: "开启后，你的对话、行程和翻译内容会发到中国北京的阿里云百炼节点处理。",
                fr: "Une fois activé, vos discussions, vos contenus de voyage et de traduction sont envoyés à Alibaba Cloud Model Studio à Pékin, en Chine continentale, pour traitement.",
                ja: "オンにすると、チャット内容、旅行内容、翻訳内容は処理のため中国本土・北京の Alibaba Cloud Model Studio に送信されます。",
                ru: "После включения ваши чаты, данные поездки и тексты для перевода будут отправляться на обработку в Alibaba Cloud Model Studio в Пекине (материковый Китай).",
                es: "Al activarlo, tus chats, tu contenido de viaje y el de traducción se envían a Alibaba Cloud Model Studio en Pekín, China continental, para su procesamiento.",
                ko: "켜면 채팅, 여행 및 번역 내용이 처리를 위해 중국 본토 베이징의 Alibaba Cloud Model Studio로 전송됩니다.",
                de: "Nach dem Einschalten werden deine Chats, Reise- und Übersetzungsinhalte zur Verarbeitung an Alibaba Cloud Model Studio in Peking, Festlandchina, gesendet."
            )
        }
    }
    static func turnOn(_ l: LioLanguage) -> String {
        l.pick(
            en: "Turn on",
            zh: "开启",
            fr: "Activer",
            ja: "オンにする",
            ru: "Включить",
            es: "Activar",
            ko: "켜기",
            de: "Einschalten"
        )
    }

    // Explicit Opt-In Pre-Use AI Consent Sheet (RT-01 / EX-02)
    static func optInTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Turn on AI processing?",
            zh: "要开启 AI 处理吗？",
            fr: "Activer le traitement IA ?",
            ja: "AI 処理をオンにしますか？",
            ru: "Включить обработку ИИ?",
            es: "¿Activar el procesamiento con IA?",
            ko: "AI 처리를 켤까요?",
            de: "KI-Verarbeitung einschalten?"
        )
    }

    static func reconfirmTitle(_ l: LioLanguage) -> String {
        l.pick(
            en: "Confirm updated AI processing",
            zh: "请确认更新后的 AI 处理说明",
            fr: "Confirmer le traitement IA mis à jour",
            ja: "更新された AI 処理の確認",
            ru: "Подтвердите обновлённую обработку ИИ",
            es: "Confirma la actualización del procesamiento con IA",
            ko: "업데이트된 AI 처리 확인",
            de: "Aktualisierte KI-Verarbeitung bestätigen"
        )
    }

    static func optInDetail(_ l: LioLanguage, region: LioAIProcessingRegion = .defaultRegion) -> String {
        switch region {
        case .singaporeInternational:
            return l.pick(
                en: "To answer chats, plan trips, translate and read menus, Go2China sends your input to Alibaba Cloud Model Studio (International) in Singapore for processing, excluding mainland China nodes. Your inputs are not used to train AI models.",
                zh: "为回答对话、规划行程、翻译和识别菜单，Go2China 会将你输入的内容发送至新加坡的阿里云百炼国际站处理（不含中国内地节点）。你的输入不会用于训练 AI 模型。",
                fr: "Pour répondre aux discussions, planifier vos voyages, traduire et lire les menus, Go2China envoie vos saisies à Alibaba Cloud Model Studio (International) à Singapour pour traitement, hors nœuds de Chine continentale. Vos saisies ne sont pas utilisées pour entraîner des modèles d’IA.",
                ja: "チャットへの回答、旅行プラン作成、翻訳、メニュー読み取りのため、Go2China は入力内容をシンガポールの Alibaba Cloud Model Studio（国際版、中国本土ノードを除く）へ送信します。入力内容は AI モデルの学習に使用しません。",
                ru: "Для ответов в чате, планирования поездок, перевода и чтения меню Go2China отправляет ваш ввод в Alibaba Cloud Model Studio (International) в Сингапуре (без узлов материкового Китая). Ваши данные не используются для обучения моделей ИИ.",
                es: "Para responder chats, planificar viajes, traducir y leer menús, Go2China envía lo que introduces a Alibaba Cloud Model Studio (International) en Singapur para su procesamiento, sin nodos de China continental. Tus entradas no se usan para entrenar modelos de IA.",
                ko: "채팅 답변, 여행 계획, 번역, 메뉴 인식을 위해 Go2China는 입력 내용을 싱가포르의 Alibaba Cloud Model Studio(국제판, 중국 본토 노드 제외)로 전송합니다. 입력 내용은 AI 모델 학습에 사용하지 않습니다.",
                de: "Für Chat-Antworten, Reiseplanung, Übersetzungen und Speisekarten-Scans sendet Go2China deine Eingaben zur Verarbeitung an Alibaba Cloud Model Studio (International) in Singapur (ohne Knoten auf dem chinesischen Festland). Deine Eingaben werden nicht zum Training von KI-Modellen verwendet."
            )
        case .beijing:
            return l.pick(
                en: "To answer chats, plan trips, translate and read menus, Go2China sends your input to Alibaba Cloud Model Studio in Beijing, mainland China, for processing. Your inputs are not used to train AI models.",
                zh: "为回答对话、规划行程、翻译和识别菜单，Go2China 会将你输入的内容发送至中国北京的阿里云百炼节点处理。你的输入不会用于训练 AI 模型。",
                fr: "Pour répondre aux discussions, planifier vos voyages, traduire et lire les menus, Go2China envoie vos saisies à Alibaba Cloud Model Studio à Pékin, en Chine continentale, pour traitement. Vos saisies ne sont pas utilisées pour entraîner des modèles d’IA.",
                ja: "チャットへの回答、旅行プラン作成、翻訳、メニュー読み取りのため、Go2China は入力内容を中国本土・北京の Alibaba Cloud Model Studio へ送信します。入力内容は AI モデルの学習に使用しません。",
                ru: "Для ответов в чате, планирования поездок, перевода и чтения меню Go2China отправляет ваш ввод в Alibaba Cloud Model Studio в Пекине (материковый Китай). Ваши данные не используются для обучения моделей ИИ.",
                es: "Para responder chats, planificar viajes, traducir y leer menús, Go2China envía lo que introduces a Alibaba Cloud Model Studio en Pekín, China continental, para su procesamiento. Tus entradas no se usan para entrenar modelos de IA.",
                ko: "채팅 답변, 여행 계획, 번역, 메뉴 인식을 위해 Go2China는 입력 내용을 중국 본토 베이징의 Alibaba Cloud Model Studio로 전송합니다. 입력 내용은 AI 모델 학습에 사용하지 않습니다.",
                de: "Für Chat-Antworten, Reiseplanung, Übersetzungen und Speisekarten-Scans sendet Go2China deine Eingaben zur Verarbeitung an Alibaba Cloud Model Studio in Peking, Festlandchina. Deine Eingaben werden nicht zum Training von KI-Modellen verwendet."
            )
        }
    }

    static func reconfirmDetail(_ l: LioLanguage, region: LioAIProcessingRegion = .defaultRegion) -> String {
        switch region {
        case .singaporeInternational:
            return l.pick(
                en: "Go2China now processes AI features exclusively through Alibaba Cloud Model Studio (International) in Singapore, excluding mainland China nodes. Please confirm whether you want to keep AI processing on.",
                zh: "Go2China 现已统一通过新加坡的阿里云百炼国际站处理 AI 功能（不含中国内地节点）。请确认是否继续开启 AI 处理。",
                fr: "Go2China traite désormais les fonctions d’IA exclusivement via Alibaba Cloud Model Studio (International) à Singapour, hors nœuds de Chine continentale. Veuillez confirmer si vous souhaitez maintenir le traitement IA activé.",
                ja: "Go2China の AI 機能は、現在シンガポールの Alibaba Cloud Model Studio（国際版、中国本土ノードを除く）のみで処理されます。AI 処理をオンのままにするかご確認ください。",
                ru: "Теперь Go2China обрабатывает функции ИИ исключительно через Alibaba Cloud Model Studio (International) в Сингапуре (без узлов материкового Китая). Подтвердите, хотите ли вы оставить обработку ИИ включённой.",
                es: "Go2China procesa ahora las funciones de IA exclusivamente a través de Alibaba Cloud Model Studio (International) en Singapur, sin nodos de China continental. Confirma si deseas mantener activado el procesamiento con IA.",
                ko: "Go2China는 이제 중국 본토 노드를 제외한 싱가포르의 Alibaba Cloud Model Studio(국제판)에서만 AI 기능을 처리합니다. AI 처리를 계속 켜 둘지 확인해 주세요.",
                de: "Go2China verarbeitet KI-Funktionen nun ausschließlich über Alibaba Cloud Model Studio (International) in Singapur (ohne Knoten auf dem chinesischen Festland). Bitte bestätige, ob die KI-Verarbeitung eingeschaltet bleiben soll."
            )
        case .beijing:
            return l.pick(
                en: "Go2China now processes AI features exclusively through Alibaba Cloud Model Studio in Beijing, mainland China. Please confirm whether you want to keep AI processing on.",
                zh: "Go2China 现已统一通过中国北京的阿里云百炼节点处理 AI 功能。请确认是否继续开启 AI 处理。",
                fr: "Go2China traite désormais les fonctions d’IA exclusivement via Alibaba Cloud Model Studio à Pékin, en Chine continentale. Veuillez confirmer si vous souhaitez maintenir le traitement IA activé.",
                ja: "Go2China の AI 機能は、現在中国本土・北京の Alibaba Cloud Model Studio のみで処理されます。AI 処理をオンのままにするかご確認ください。",
                ru: "Теперь Go2China обрабатывает функции ИИ исключительно через Alibaba Cloud Model Studio в Пекине (материковый Китай). Подтвердите, хотите ли вы оставить обработку ИИ включённой.",
                es: "Go2China procesa ahora las funciones de IA exclusivamente a través de Alibaba Cloud Model Studio en Pekín, China continental. Confirma si deseas mantener activado el procesamiento con IA.",
                ko: "Go2China는 이제 중국 본토 베이징의 Alibaba Cloud Model Studio에서만 AI 기능을 처리합니다. AI 처리를 계속 켜 둘지 확인해 주세요.",
                de: "Go2China verarbeitet KI-Funktionen nun ausschließlich über Alibaba Cloud Model Studio in Peking, Festlandchina. Bitte bestätige, ob die KI-Verarbeitung eingeschaltet bleiben soll."
            )
        }
    }

    static func optInOfflineNote(_ l: LioLanguage) -> String {
        l.pick(
            en: "If you keep AI off, offline tools, saved items, show cards and SOS stay fully available. You can change this anytime in Privacy settings.",
            zh: "如果暂不开启，离线工具箱、收藏、出示卡和 SOS 仍可正常使用。你可以随时在隐私设置中更改。",
            fr: "Si vous laissez l’IA désactivée, les outils hors ligne, les favoris, les cartes à montrer et le SOS restent entièrement disponibles. Vous pouvez changer ce choix à tout moment dans les réglages de confidentialité.",
            ja: "AI をオフのままにしても、オフラインツール、保存項目、見せるカード、SOS はそのまま使えます。この設定はプライバシー設定からいつでも変更できます。",
            ru: "Если оставить ИИ выключенным, офлайн-инструменты, сохранённые места, карточки показа и SOS останутся полностью доступны. Выбор можно изменить в любой момент в настройках конфиденциальности.",
            es: "Si mantienes la IA desactivada, las herramientas sin conexión, los elementos guardados, las tarjetas para mostrar y el SOS seguirán disponibles. Puedes cambiarlo cuando quieras en los ajustes de privacidad.",
            ko: "AI를 꺼 두어도 오프라인 도구, 저장 항목, 보여주기 카드, SOS는 모두 정상적으로 사용할 수 있습니다. 개인정보 설정에서 언제든 변경할 수 있습니다.",
            de: "Wenn du die KI ausgeschaltet lässt, bleiben Offline-Tools, Gespeichertes, Zeigekarten und SOS vollständig verfügbar. Du kannst diese Wahl jederzeit in den Datenschutzeinstellungen ändern."
        )
    }

    static func allowAI(_ l: LioLanguage) -> String {
        l.pick(
            en: "Turn on AI processing",
            zh: "开启 AI 处理",
            fr: "Activer le traitement IA",
            ja: "AI 処理をオンにする",
            ru: "Включить обработку ИИ",
            es: "Activar procesamiento con IA",
            ko: "AI 처리 켜기",
            de: "KI-Verarbeitung einschalten"
        )
    }

    static func keepAIOff(_ l: LioLanguage) -> String {
        l.pick(
            en: "Keep AI off",
            zh: "暂不开启",
            fr: "Laisser l’IA désactivée",
            ja: "今はオンにしない",
            ru: "Оставить ИИ выключенным",
            es: "Mantener IA desactivada",
            ko: "지금은 끄기 유지",
            de: "KI ausgeschaltet lassen"
        )
    }

    /// Shown where an AI feature is stopped.
    static func aiOff(_ l: LioLanguage, paths: LioPrivacyPaths? = nil) -> String {
        let path = paths?.privacy(l) ?? l.pick(
            en: "Me → Privacy",
            zh: "「我的」→「隐私」",
            fr: "Moi → Confidentialité",
            ja: "マイページ → プライバシー",
            ru: "Профиль → Конфиденциальность",
            es: "Yo → Privacidad",
            ko: "내 정보 → 개인정보",
            de: "Ich → Datenschutz"
        )
        return l.pick(
            en: "AI processing is off. You can turn it back on under \(path).",
            zh: "已关闭 AI 处理，可在\(path)里重新开启。",
            fr: "Le traitement IA est désactivé. Vous pouvez le réactiver sous \(path).",
            ja: "AI 処理はオフです。\(path) から再びオンにできます。",
            ru: "Обработка ИИ выключена. Её можно снова включить в разделе «\(path)».",
            es: "El procesamiento con IA está desactivado. Puedes volver a activarlo en \(path).",
            ko: "AI 처리가 꺼져 있습니다. \(path)에서 다시 켤 수 있습니다.",
            de: "Die KI-Verarbeitung ist aus. Du kannst sie unter \(path) wieder einschalten."
        )
    }
}
