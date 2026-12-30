package cn.go2china.android

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.commerce.L1LinkResolution
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.tools.CustomTabsLauncher
import cn.go2china.android.hk.tools.picks.PickWishlist
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.AppNavigation
import kotlinx.coroutines.launch
import java.io.IOException

@Composable
internal fun SettingsScreen(zh: Boolean, nav: AppNavigation, client: HkClient, probe: String?) {
    val prefs = LocalDisplay.current
    val context = LocalContext.current
    val locale = G2CLocale.normalize(prefs.language)
    val scope = rememberCoroutineScope()
    var aiDialog by remember { mutableStateOf(false) }
    var saving by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf(false) }
    var wishes by remember { mutableStateOf(false) }
    if (wishes) PickWishlist(prefs.language) { wishes = false }
    var languagePicker by remember { mutableStateOf(false) }
    var deletionDialog by remember { mutableStateOf(false) }
    var about by remember { mutableStateOf(false) }
    BackHandler(saving) {}
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 18.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Group {
            Option(G2CCopy.settingsMyProfile(locale)) { nav.open(AppDestination.Me) }
            Option(if (probe == null) G2CCopy.settingsManageAccount(locale) else G2CCopy.settingsSwitchDemoAccount(locale)) {
                nav.open(AppDestination.Account)
            }
            if (probe == null) {
                Option(G2CCopy.settingsDeleteAccountEntry(locale)) { deletionDialog = true }
            }
        }
        Group {
            Option(G2CCopy.settingsLanguageLabel(locale), locale.nativeName) { languagePicker = true }
            Text(
                G2CCopy.settingsAppearanceLabel(locale),
                Modifier.padding(horizontal = 16.dp, vertical = 8.dp).semantics { heading() },
            )
            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, bottom = 12.dp)) {
                Appearance.entries.forEachIndexed { index, item ->
                    SegmentedButton(
                        selected = item == prefs.appearance, onClick = { prefs.select(item) },
                        shape = SegmentedButtonDefaults.itemShape(index, Appearance.entries.size), icon = {},
                    ) {
                        Text(when (item) {
                            Appearance.System -> G2CCopy.appearanceSystem(locale)
                            Appearance.Light -> G2CCopy.appearanceLight(locale)
                            Appearance.Dark -> G2CCopy.appearanceDark(locale)
                        })
                    }
                }
            }
        }
        Group {
            Option(G2CCopy.settingsPrivacyPermissions(locale)) { nav.privacy() }
            val title = if (nav.isProbe) G2CCopy.settingsSampleReplies(locale) else G2CCopy.settingsAiProcessing(locale)
            Row(Modifier.fillMaxWidth().heightIn(min = 54.dp).clickable(enabled = !saving, role = Role.Switch) { aiDialog = true }
                .padding(horizontal = 16.dp, vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(title, Modifier.weight(1f))
                Switch(checked = nav.canSendToLio, enabled = !saving, onCheckedChange = null)
            }
            if (error) Text(G2CCopy.settingsSaveError(locale),
                Modifier.padding(16.dp), color = MaterialTheme.colorScheme.error)
        }
        Group {
            Option(G2CCopy.settingsMyWishlist(locale)) { wishes = true }
            Option(G2CCopy.settingsOfflineRoadbook(locale)) { nav.open(AppDestination.Roadbook) }
            Option(G2CCopy.settingsTripReminders(locale)) { nav.reminders() }
            Option(G2CCopy.localSupportTitle(locale)) { nav.open(AppDestination.Help) }
            Option(G2CCopy.settingsAbout(locale), "Android") { about = true }
        }
        Spacer(Modifier.height(4.dp))
    }
    if (aiDialog) {
        val enable = !nav.canSendToLio
        AlertDialog(
            onDismissRequest = { aiDialog = false },
            title = { Text(if (nav.isProbe) G2CCopy.settingsSampleReplies(locale) else G2CCopy.settingsAiProcessing(locale)) },
            text = {
                Text(when {
                    nav.isProbe -> G2CCopy.pick(
                        locale,
                        en = "This demo uses local examples only. Nothing is uploaded and no account consent changes.",
                        zh = "本次演示只使用本机示例，不会上传信息或改变真实授权。",
                        ja = "このデモは端末内のサンプルのみを使用します。アップロードや同意の変更はありません。",
                        ko = "이 데모는 기기 내 샘플만 사용합니다. 업로드나 계정 동의 변경은 발생하지 않습니다.",
                        fr = "Cette démo utilise uniquement des exemples locaux. Rien n'est envoyé et aucun consentement ne change.",
                        es = "Esta demo usa solo ejemplos locales. No se sube nada ni cambia ningún consentimiento.",
                        ru = "В этой демо-версии используются только локальные примеры без отправки данных.",
                        de = "Diese Demo nutzt nur lokale Beispiele. Es werden keine Daten hochgeladen.",
                    )
                    enable -> G2CCopy.pick(
                        locale,
                        en = "Once on, your chats and translation content are sent to Alibaba Cloud Model Studio in Beijing, mainland China, for processing; some chat replies are generated by DeepSeek in mainland China.",
                        zh = "开启后，你的对话和翻译内容会发到中国大陆北京的阿里云百炼处理；部分聊天回答由中国大陆的 DeepSeek 生成。",
                        ja = "オンにすると、チャットおよび翻訳内容は中国本土（北京）のAlibaba Cloud Model Studioで処理され、一部の回答は中国本土のDeepSeekによって生成されます。",
                        ko = "활성화하면 대화 및 번역 내용이 중국 본토 베이징의 Alibaba Cloud Model Studio로 전송되어 처리되며, 일부 답변은 중국 본토 DeepSeek에서 생성됩니다.",
                        fr = "Une fois activé, vos échanges et traductions sont traités par Alibaba Cloud Model Studio à Pékin (Chine continentale) ; certaines réponses sont générées par DeepSeek en Chine continentale.",
                        es = "Al activarlo, tus chats y traducciones se envían a Alibaba Cloud Model Studio en Pekín (China continental); algunas respuestas son generadas por DeepSeek en China continental.",
                        ru = "После включения чаты и переводы обрабатываются Alibaba Cloud Model Studio в Пекине (материковый Китай); часть ответов формируется DeepSeek в материковом Китае.",
                        de = "Nach Aktivierung werden Chats und Übersetzungen über Alibaba Cloud Model Studio in Peking (Festlandchina) verarbeitet; einige Antworten stammen von DeepSeek in Festlandchina.",
                    )
                    else -> G2CCopy.pick(
                        locale,
                        en = "New AI chats and translations will stop. Requests already sent can’t be recalled. This choice applies to this account on this device.",
                        zh = "关闭后不能再发起 AI 对话或翻译，已发出的请求无法召回。此选择仅对本机当前账号生效。",
                        ja = "新しいAIチャットと翻訳は停止します。送信済みリクエストは取り消せません。この設定は本端末の現在のアカウントにのみ適用されます。",
                        ko = "새 AI 대화와 번역이 중단됩니다. 이미 전송된 요청은 회수할 수 없습니다. 이 선택은 현재 기기의 이 계정에만 적용됩니다.",
                        fr = "Les nouveaux échanges et traductions IA s'arrêteront. Les requêtes déjà envoyées ne peuvent être annulées. Ce choix s'applique à ce compte sur cet appareil.",
                        es = "Se detendrán los nuevos chats y traducciones con IA. Las solicitudes ya enviadas no se pueden cancelar. Esta opción aplica a esta cuenta en este dispositivo.",
                        ru = "Новые запросы к ИИ и переводы остановятся. Уже отправленные запросы нельзя отозвать. Выбор действует для этого аккаунта на этом устройстве.",
                        de = "Neue KI-Chats und Übersetzungen werden gestoppt. Bereits gesendete Anfragen können nicht zurückgerufen werden. Gilt für dieses Konto auf diesem Gerät.",
                    )
                })
            },
            confirmButton = {
                TextButton(onClick = {
                    aiDialog = false
                    saving = true
                    scope.launch {
                        try {
                            if (!client.isCurrent()) return@launch
                            if (!nav.isProbe) prefs.saveAI(client.scope, enable)
                            if (client.isCurrent()) nav.canSendToLio = enable
                            error = false
                        } catch (_: IOException) {
                            error = true
                        } finally {
                            saving = false
                        }
                    }
                }) { Text(if (enable) G2CCopy.settingsTurnOn(locale) else G2CCopy.settingsTurnOff(locale)) }
            },
            dismissButton = { TextButton(onClick = { aiDialog = false }) { Text(G2CCopy.cancelButton(locale)) } },
        )
    }
    if (languagePicker) {
        LanguagePickerDialog(prefs = prefs, locale = locale) { languagePicker = false }
    }
    if (deletionDialog) AlertDialog(
        onDismissRequest = { deletionDialog = false },
        title = { Text(G2CCopy.settingsDeleteAccountEntry(locale)) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(G2CCopy.accountDeletionSummary(locale))
                if (probe == null) {
                    OutlinedButton(
                        onClick = {
                            deletionDialog = false
                            CustomTabsLauncher.launch(
                                context,
                                L1LinkResolution.OpenCustomTab(
                                    url = "https://go2china.space/account-deletion",
                                    host = "go2china.space",
                                    partnerId = null,
                                    officialOnly = true,
                                    affiliateActive = false,
                                    disclosureRequired = false,
                                ),
                            )
                        },
                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                    ) {
                        Text(G2CCopy.accountDeletionOpenWeb(locale))
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = {
                deletionDialog = false
                nav.privacy()
            }) { Text(G2CCopy.accountDeletionOpenPrivacy(locale)) }
        },
        dismissButton = { TextButton(onClick = { deletionDialog = false }) { Text(G2CCopy.closeButton(locale)) } },
    )
    if (about) AlertDialog(
        onDismissRequest = { about = false },
        title = { Text("Go2China") },
        text = {
            Text(when {
                nav.isProbe -> G2CCopy.pick(
                    locale,
                    en = "Android offline demo\n\nTrips, replies and accounts are local samples. Please leave out personal details.",
                    zh = "Android 离线演示版\n\n行程、问答和账号均为本机样例。请勿输入个人资料。",
                    ja = "Android オフラインデモ\n\n旅程・回答・アカウントは端末内サンプルです。個人情報は入力しないでください。",
                    ko = "Android 오프라인 데모\n\n여행, 답변, 계정은 기기 내 샘플입니다. 개인정보를 입력하지 마세요.",
                    fr = "Démo hors ligne Android\n\nVoyages, réponses et comptes sont des exemples locaux. Ne saisissez pas de données personnelles.",
                    es = "Demo sin conexión Android\n\nViajes, respuestas y cuentas son ejemplos locales. No introduzcas datos personales.",
                    ru = "Офлайн-демо Android\n\nПоездки, ответы и аккаунты — локальные примеры. Не вводите личные данные.",
                    de = "Android Offline-Demo\n\nReisen, Antworten und Konten sind lokale Beispiele. Bitte keine persönlichen Daten eingeben.",
                )
                !cn.go2china.android.BuildConfig.DEBUG -> G2CCopy.pick(
                    locale,
                    en = "Go2China for Android ${cn.go2china.android.BuildConfig.VERSION_NAME}\n\nYour travel companion for China. Sign in to use online services. ${G2CCopy.aiDisclaimer(locale)}",
                    zh = "Go2China Android ${cn.go2china.android.BuildConfig.VERSION_NAME}\n\n您的中国旅行智能助手。登录并验证账号后可使用全部在线服务；${G2CCopy.aiDisclaimer(locale)}",
                    ja = "Go2China Android ${cn.go2china.android.BuildConfig.VERSION_NAME}\n\n中国旅行のスマートアシスタント。オンライン機能はサインイン後に利用できます。${G2CCopy.aiDisclaimer(locale)}",
                    ko = "Go2China Android ${cn.go2china.android.BuildConfig.VERSION_NAME}\n\n중국 여행 스마트 어시스턴트. 로그인 후 온라인 기능을 이용할 수 있습니다. ${G2CCopy.aiDisclaimer(locale)}",
                    fr = "Go2China pour Android ${cn.go2china.android.BuildConfig.VERSION_NAME}\n\nVotre compagnon de voyage en Chine. Connectez-vous pour les services en ligne. ${G2CCopy.aiDisclaimer(locale)}",
                    es = "Go2China para Android ${cn.go2china.android.BuildConfig.VERSION_NAME}\n\nTu asistente de viaje en China. Inicia sesión para los servicios en línea. ${G2CCopy.aiDisclaimer(locale)}",
                    ru = "Go2China для Android ${cn.go2china.android.BuildConfig.VERSION_NAME}\n\nВаш помощник в путешествии по Китаю. Войдите для онлайн-функций. ${G2CCopy.aiDisclaimer(locale)}",
                    de = "Go2China für Android ${cn.go2china.android.BuildConfig.VERSION_NAME}\n\nIhr Reisebegleiter für China. Für Online-Dienste bitte anmelden. ${G2CCopy.aiDisclaimer(locale)}",
                )
                else -> G2CCopy.pick(
                    locale,
                    en = "Internal Android build\n\nUse test details only. Sign in and verify your account before using online services.",
                    zh = "Android 内部测试版\n\n请使用测试资料，勿输入真实旅客信息。登录或核实账号后再使用在线服务。",
                    ja = "Android 内部テスト版\n\nテスト情報のみ使用し、実在の個人情報は入力しないでください。",
                    ko = "Android 내부 테스트 빌드\n\n테스트 정보만 사용하고 실제 여행객 개인정보는 입력하지 마세요.",
                    fr = "Version interne Android\n\nUtilisez uniquement des données de test.",
                    es = "Compilación interna Android\n\nUsa solo datos de prueba.",
                    ru = "Внутренняя сборка Android\n\nИспользуйте только тестовые данные.",
                    de = "Interner Android-Build\n\nBitte ausschließlich Testdaten verwenden.",
                )
            })
        },
        confirmButton = { TextButton(onClick = { about = false }) { Text(G2CCopy.doneButton(locale)) } },
    )
}

@Composable
internal fun LanguagePickerDialog(
    prefs: DisplayPreferences,
    locale: G2CLocale,
    onDismiss: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(G2CCopy.selectLanguageTitle(locale)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                G2CLocale.entries.forEach { entry ->
                    TextButton(
                        onClick = {
                            prefs.selectLanguage(entry.code)
                            onDismiss()
                        },
                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                    ) {
                        val suffix = if (entry.code == prefs.language) " ✓" else ""
                        Text("${entry.nativeName} (${entry.code})$suffix")
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text(G2CCopy.doneButton(locale)) } },
    )
}

@Composable
internal fun Group(content: @Composable ColumnScope.() -> Unit) {
    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp),
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = .68f)),
        color = MaterialTheme.colorScheme.surface.copy(alpha = .9f)) {
        Column(Modifier.padding(vertical = 4.dp), content = content)
    }
}

@Composable
internal fun Option(title: String, detail: String? = null, click: () -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 54.dp).clickable(role = Role.Button, onClick = click)
        .padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(title, Modifier.weight(1f))
        if (detail != null) Text(detail, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
