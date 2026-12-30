package cn.go2china.android.hk.me

import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale

/**
 * 8-language privacy & consent notices for Me → Privacy (aligned with Privacy Policy v2.0;
 * strictly excludes legacy third-party consumer AI vendor disclosures).
 */
internal fun privacyNotice(kind: ConsentKind, language: String): String {
    val locale = G2CLocale.normalize(language)
    return when (kind) {
        ConsentKind.MEMORY -> G2CCopy.pick(
            locale,
            en = "Once on, Lio suggests preferences and facts it could remember from your chats (chat content is processed by our travel AI service for this). Suggestions are stored with your account on our servers and become memories used in later chats only when you tap Remember. You can view, pause, edit, or delete memories at any time, or turn this off under Me → Privacy. Please do not save sensitive health, ID, religious, or third-party personal information.",
            zh = "开启后，Lio 会根据对话提出可以记住的偏好与事实（为此，对话内容会发给旅行 AI 服务处理）。这些建议会随你的账号保存在服务器上；你点「记住」后才成为记忆，用于以后的对话。你可以随时查看、暂停、修改和删除记忆，或在「我的 → 隐私与记忆」里关闭。请不要让它记住健康、证件、宗教等敏感信息，或可识别他人的信息。",
            ja = "オンにすると、Lio が会話から旅行の好みや事実を記憶候補として提案します。候補はアカウントに保存され、「記憶する」をタップした場合のみ今後の会話に利用されます。「マイページ → プライバシーと記憶」からいつでも確認・停止・削除できます。健康・身分証・宗教などの機微な情報は保存しないでください。",
            ko = "활성화하면 Lio가 대화에서 여행 선호와 사실을 기억 후보로 제안합니다. 제안은 계정에 저장되며 '기억하기'를 누른 항목만 이후 대화에 사용됩니다. 「내 정보 → 개인정보 및 기억」에서 언제든지 확인·중지·삭제할 수 있습니다. 건강, 신분증, 종교 등 민감 정보는 저장하지 마세요.",
            fr = "Une fois activé, Lio propose des préférences et faits issus de vos discussions. Ils ne deviennent des souvenirs utilisés dans les échanges suivants que lorsque vous appuyez sur Mémoriser. Vous pouvez consulter, suspendre ou supprimer vos souvenirs à tout moment dans Moi → Confidentialité. N'enregistrez pas de données sensibles (santé, pièces d'identité, religion).",
            es = "Al activarlo, Lio sugiere preferencias y datos de tus conversaciones. Solo pasan a ser recuerdos usados en futuros chats cuando tocas Recordar. Puedes ver, pausar o eliminar recuerdos en cualquier momento en Yo → Privacidad. No guardes datos sensibles de salud, documentos ni religión.",
            ru = "После включения Lio предлагает запомнить предпочтения и факты из чата. Они используются в дальнейших диалогах только после нажатия «Запомнить». Управлять записями или отключить функцию можно в разделе Профиль → Конфиденциальность. Не сохраняйте чувствительные медицинские, паспортные или религиозные данные.",
            de = "Nach Aktivierung schlägt Lio Reisepräferenzen und Fakten aus Ihren Chats vor. Sie werden erst nach Tippen auf Merken in künftigen Chats genutzt. Sie können Einträge jederzeit unter Profil → Datenschutz ansehen, pausieren oder löschen. Bitte keine sensiblen Gesundheits-, Ausweis- oder Religionsdaten speichern.",
        )
        ConsentKind.REVIEW -> G2CCopy.pick(
            locale,
            en = """What: only if you agree, and only from chats after you agree, we sample a small portion of your Lio chats from time to time (your messages and Lio’s replies, excluding your saved memories). An automated process de-identifies the sample on our servers in Hong Kong first.

Why and how: authorized Go2China quality-review staff inspect de-identified samples to identify where Lio answered inaccurately or failed to help. We do not use these samples to train AI models and do not send them to external consumer AI services.

Main effect on you: automated de-identification only detects common formats. Names, addresses, itineraries, or sensitive details phrased indirectly may remain in free text.

Retention & withdrawal: reviewed copies are deleted once reviewed and kept no longer than 30 days. Declining does not affect any other app feature. You can withdraw consent at any time under Me → Privacy or by emailing hello@go2china.space; withdrawal does not affect processing already completed.""",
            zh = """做什么：只有你同意后，我们才会读取你的对话，而且只从你同意之后的对话中不定期抽取一小部分（你发的文字和 Lio 的回答，不含你保存的记忆），先在我们位于中国香港的服务器上由程序去标识。

目的和方式：去标识后仅由获得授权的 Go2China 质量审阅人员查阅，用于找出 Lio 答错或未帮上的地方并改进服务质量。我们不会将这些对话用于训练 AI 模型，也不会转交给外部个人 AI 服务。

对你的主要影响：程序去标识只能识别常见格式，人名、地址、行踪或换了说法的敏感信息仍可能留在自由文本中。

保存与撤回：审阅副本读完即删，最长保存不超过 30 天。不同意不影响 App 的任何其他功能。你可以随时在「我的 → 隐私与记忆」撤回，或发邮件至 hello@go2china.space 撤回；撤回不影响撤回前已完成的处理。""",
            ja = """内容：同意された場合のみ、同意後の Lio との会話（保存済み記憶は除く）から少量を抽出し、まず香港サーバー上で自動的に匿名化処理を行います。

目的と方法：匿名化されたサンプルは Go2China の品質審査担当者のみが閲覧し、回答品質の改善に役立てます。AI モデルの学習や外部の個人向け AI サービスへの提供は行いません。

影響と保存期間：自動匿名化は一般的な形式のみを検出するため、自由記述に個人情報が残る場合があります。確認済みの写しは確認後速やかに削除され、最長30日を超えて保持しません。同意しなくても他の機能に影響はなく、「マイページ → プライバシーと記憶」または hello@go2china.space からいつでも撤回できます。""",
            ko = """내용: 동의한 경우에만 동의 이후 Lio 대화(저장된 기억 제외)의 일부를 비정기 추출하여 먼저 홍콩 서버에서 자동 비식별화합니다.

목적 및 방식: 비식별화된 샘플은 권한이 부여된 Go2China 품질 검토 담당자만 열람하여 답변 오류를 개선합니다. AI 모델 학습에 사용하지 않으며 외부 개인용 AI 서비스로 전송하지 않습니다.

보관 및 철회: 검토 사본은 확인 즉시 삭제되며 최대 30일을 초과하여 보관하지 않습니다. 미동의 시에도 다른 기능에 영향이 없으며, 「내 정보 → 개인정보 및 기억」 또는 hello@go2china.space 로 언제든 동의를 철회할 수 있습니다.""",
            fr = """Objet : uniquement avec votre accord, nous prélevons ponctuellement un petit échantillon de vos échanges ultérieurs avec Lio (hors souvenirs enregistrés), préalablement désidentifié sur nos serveurs à Hong Kong.

Finalité : seuls des membres habilités de l'équipe qualité Go2China consultent ces extraits pour corriger les erreurs de Lio. Nous n'utilisons pas ces échanges pour entraîner des modèles d'IA et ne les transmettons à aucun service d'IA grand public externe.

Conservation et retrait : les copies sont supprimées après lecture (30 jours maximum). Refuser n'affecte aucune autre fonction. Vous pouvez retirer votre accord à tout moment dans Moi → Confidentialité ou à hello@go2china.space.""",
            es = """Qué hacemos: solo si aceptas, tomamos ocasionalmente una pequeña muestra de tus chats posteriores con Lio (sin incluir tus recuerdos guardados), desidentificada primero en nuestros servidores de Hong Kong.

Finalidad: solo personal autorizado de control de calidad de Go2China revisa estas muestras para mejorar la precisión de Lio. No las usamos para entrenar modelos de IA ni las enviamos a servicios externos de IA para consumidores.

Conservación y retirada: las copias se eliminan tras su revisión y nunca se conservan más de 30 días. No aceptar no afecta a ninguna otra función. Puedes retirar tu consentimiento en Yo → Privacidad o en hello@go2china.space.""",
            ru = """Что обрабатывается: только с вашего согласия мы выборочно проверяем небольшую часть последующих диалогов с Lio (без сохранённых воспоминаний) после автоматического обезличивания на серверах в Гонконге.

Цель и способ: обезличенные фрагменты просматривают только уполномоченные специалисты контроля качества Go2China для исправления ошибок. Данные не используются для обучения ИИ и не передаются сторонним потребительским ИИ-сервисам.

Хранение и отзыв: копии удаляются после проверки и хранятся не более 30 дней. Отказ не ограничивает работу приложения. Отозвать согласие можно в Профиль → Конфиденциальность или по адресу hello@go2china.space.""",
            de = """Umfang: Nur mit Ihrer Einwilligung werten wir gelegentlich eine kleine Stichprobe späterer Lio-Chats aus (ohne gespeicherte Erinnerungen), nachdem diese auf unseren Servern in Hongkong automatisch pseudonymisiert wurden.

Zweck: Ausschließlich autorisierte Go2China-Qualitätsprüfer sichten diese Stichproben zur Fehlerbehebung. Wir nutzen sie nicht zum Training von KI-Modellen und senden sie an keine externen Verbraucher-KI-Dienste.

Speicherung & Widerruf: Prüfkopien werden nach Sichtung gelöscht (maximal 30 Tage). Eine Ablehnung beeinträchtigt keine anderen Funktionen. Widerruf jederzeit unter Profil → Datenschutz oder per E-Mail an hello@go2china.space.""",
        )
    }
}
