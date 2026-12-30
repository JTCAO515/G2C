package cn.go2china.android.hk.me

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.findViewTreeLifecycleOwner
import cn.go2china.android.R
import cn.go2china.android.hk.commerce.TripPassComplianceGate
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.shell.*
import kotlinx.coroutines.*

internal fun Issue.message(language: String): String {
    fun t(en: String, zh: String) = if (language == "zh") zh else en
    return when (this) {
        Issue.SESSION -> t("Sign in again.","请重新登录。")
        Issue.NOT_OPEN, Issue.ISOLATED_ONLY -> t("Unavailable in this build.","当前版本未开放。")
        Issue.INVALID, Issue.UNDER_AGE -> t("The request was rejected.","请求未通过。")
        Issue.DENIED -> t("This account doesn’t have access.","当前账号无权查看。")
        Issue.CONSENT -> t("Memory is off.","记忆未启用。")
        Issue.CONFLICT, Issue.STALE -> t("The record changed. Refresh first.","记录已变化，请重新查看。")
        Issue.LIMIT -> t("Limit reached. Try later.","已达限额，请稍后再试。")
        Issue.INVALID_REPLY -> t("Couldn’t verify the response.","无法验证返回内容。")
        Issue.UNKNOWN, Issue.PENDING -> t("Outcome unknown. Check the original request.","结果未确认，请核对原请求。")
        Issue.UNAVAILABLE -> t("Couldn’t load this information.","暂时无法读取。")
    }
}

private enum class Page { HOME, PROFILE, AVATAR, UNDERSTANDING, CARDS, INVITE, PRIVACY, USAGE, FEEDBACK }

@Composable
internal fun HkMeScreen(client: HkClient,language: String,onSignedOut: () -> Unit) {
    val owner = LocalView.current.findViewTreeLifecycleOwner()
    var visible by remember(client) { mutableStateOf(true) }
    var picking by remember(client) { mutableStateOf(false) }
    DisposableEffect(owner) {
        val listener = LifecycleEventObserver { _,event ->
            if (event == Lifecycle.Event.ON_STOP) visible = false
            if (event == Lifecycle.Event.ON_START) { visible = true; picking = false }
        }
        owner?.lifecycle?.addObserver(listener)
        onDispose { owner?.lifecycle?.removeObserver(listener) }
    }
    if (!client.isCurrent()) {
        Text(Issue.SESSION.message(language),Modifier.padding(20.dp))
        return
    }
    if (visible || picking) key(client,language) { MeContent(client,language,onSignedOut) { picking = it } }
}

@Composable
private fun MeContent(client: HkClient,language: String,onSignedOut: () -> Unit,picker: (Boolean) -> Unit) {
    val nav = LocalAppNavigation.current
    val context = LocalContext.current
    val api = remember { MeApi(client) }
    val store = remember { WalletStore(client,context.noBackupFilesDir,::walletKey) }
    val zh = language == "zh"
    fun t(en: String,ch: String) = if (zh) ch else en
    var page by remember { mutableStateOf(Page.HOME) }
    var cardCount by remember { mutableStateOf<Int?>(null) }
    var profile by remember { mutableStateOf<Profile?>(null) }
    var nickname by remember(api) { mutableStateOf<InvitationNickname?>(null) }
    fun invitationSource(verified: Profile?) {
        nickname?.revoke()
        nickname = verified?.let { InvitationNickname.fromRequestedProfile(api,it) }
    }
    var avatar by remember { mutableStateOf<String?>(null) }
    var mid by remember { mutableStateOf<String?>(null) }
    var fromStory by remember { mutableStateOf(false) }
    var story by remember { mutableStateOf<Story?>(null) }
    var profileError by remember { mutableStateOf<Issue?>(null) }
    var avatarError by remember { mutableStateOf<Issue?>(null) }
    var refresh by remember { mutableIntStateOf(0) }
    var busy by remember { mutableStateOf(false) }
    val scroll = rememberScrollState()
    fun open(next: Page) {
        fromStory = page == Page.UNDERSTANDING
        if (next != Page.FEEDBACK) mid = null
        if (next == Page.PRIVACY) story = null
        page = next
    }
    fun back() {
        val reply = mid != null
        mid = null
        page = if (fromStory) Page.UNDERSTANDING else Page.HOME
        fromStory = false
        if (reply) nav.open(AppDestination.Lio)
    }
    LaunchedEffect(nav.feedbackMessageId, nav.privacyRequested, nav.appLinkWalletSection) {
        val message = nav.feedbackMessageId
        val walletSection = nav.appLinkWalletSection
        if (message != null) {
            mid = message
            open(Page.FEEDBACK)
            nav.consumeFeedback()
        } else if (nav.privacyRequested) {
            open(Page.PRIVACY)
            nav.consumePrivacy()
        } else if (walletSection != null) {
            if (walletSection == "cards" || walletSection == "orders") {
                open(Page.CARDS)
            }
            nav.consumeAppLinkWalletSection()
        }
    }
    LaunchedEffect(store) { cardCount = localWallet { store.read() }?.cards?.size }
    LaunchedEffect(page,refresh) {
        busy = true
        val probe = nav.isProbe && page == Page.HOME
        try {
            if (probe || page == Page.PROFILE || page == Page.UNDERSTANDING) {
                profileError = null
                if (!probe) invitationSource(null)
                try {
                    val read = withContext(Dispatchers.IO) { api.profile() }
                    profile = read
                    // Probe preloading may invalidate an earlier choice, never create one.
                    if (!probe) invitationSource(read)
                    else if (nickname?.matches(read,api) == false) invitationSource(null)
                } catch (e: MeFailure) {
                    invitationSource(null)
                    profile = null
                    profileError = e.issue
                }
            }
            if (probe || page == Page.AVATAR) {
                avatarError = null
                try { avatar = withContext(Dispatchers.IO) { api.avatar() } }
                catch (e: MeFailure) { avatar = null; avatarError = e.issue }
            }
            if (probe || page == Page.UNDERSTANDING) {
                story = null
                story = withContext(Dispatchers.IO) { api.readStory(language) }
            }
        } finally { busy = false }
    }
    BackHandler(enabled = page != Page.HOME) { back() }
    if (page != Page.HOME) ImmersivePage()
    val bg = MaterialTheme.colorScheme.background
    val light = MaterialTheme.colorScheme.onSurface.red < 0.5f
    val wash = Brush.verticalGradient(if (light) listOf(Color(0xffdcecff),Color(0xfff0f1fc),Color(0xffffeee4))
        else listOf(Color(0xff192e45),bg))
    Box(Modifier.fillMaxSize().background(wash)) {
        when (page) {
            Page.HOME -> Column(Modifier.fillMaxSize().verticalScroll(scroll).padding(horizontal = 16.dp,vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp)) {
                val meLocale = G2CLocale.normalize(language)
                Row(Modifier.fillMaxWidth(),verticalAlignment = Alignment.CenterVertically) {
                    val portrait = portraits[avatar]
                    Box(Modifier.size(64.dp).clip(CircleShape).background(MaterialTheme.colorScheme.surface)
                        .clickable { open(Page.AVATAR) },contentAlignment = Alignment.Center) {
                        if (portrait == null) Icon(Icons.Default.AccountCircle,t("Avatar","头像"),Modifier.size(58.dp),
                            tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        else Image(painterResource(portrait.art),t("Avatar","头像"),Modifier.fillMaxSize())
                    }
                    Row(Modifier.weight(1f).clickable { open(Page.PROFILE) }.padding(start = 10.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Text(profile?.name ?: G2CCopy.tabMe(meLocale),Modifier.weight(1f,fill = false),
                            style = MaterialTheme.typography.titleLarge,fontWeight = FontWeight.ExtraBold,
                            maxLines = 2,overflow = TextOverflow.Ellipsis)
                        Icon(Icons.Default.Edit,G2CCopy.settingsMyProfile(meLocale),Modifier.padding(10.dp).size(19.dp))
                    }
                    IconButton(onClick = { nav.open(AppDestination.Settings) }, modifier = Modifier.size(48.dp)) {
                        Icon(Icons.Default.Settings,G2CCopy.settingsTitle(meLocale))
                    }
                }
                MeSurface(onClick = { open(Page.UNDERSTANDING) }) {
                    StoryText(profile,profileError,story,language,preview = true)
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(G2CCopy.meReadMore(meLocale),fontWeight = FontWeight.Bold,color = MaterialTheme.colorScheme.tertiary)
                        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight,null,tint = MaterialTheme.colorScheme.tertiary)
                    }
                }
                MeRow(G2CCopy.meMyCards(meLocale),Icons.Default.Person,cardCount?.let {
                    if (zh) "$it 张" else if (it == 1) "1 card" else "$it cards"
                }) { open(Page.CARDS) }
                MeSurface(onClick = { open(Page.INVITE) }) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(G2CCopy.meInvitation(meLocale),fontSize = 22.sp,fontWeight = FontWeight.ExtraBold)
                            Text(t("Share a postcard  ›","分享明信片  ›"),style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        Box(Modifier.weight(1f).aspectRatio(1.46f).rotate(-6f).background(Color.White).padding(5.dp)) {
                            Image(painterResource(R.drawable.tf105e_cover_beijing),null,Modifier.fillMaxSize(),contentScale = ContentScale.Crop)
                            Image(painterResource(R.drawable.tf105e_stamp_beijing),null,
                                Modifier.align(Alignment.TopEnd).padding(5.dp).width(48.dp).background(Color.White).padding(3.dp))
                        }
                    }
                }
                MeRow(G2CCopy.mePrivacyMemory(meLocale),Icons.Default.Lock) { open(Page.PRIVACY) }
                MeRow(G2CCopy.meFeedback(meLocale),Icons.Default.Email) { open(Page.FEEDBACK) }
                if (!TripPassComplianceGate.canShowExternalWebCheckoutForDigitalPass()) {
                    MeSurface {
                        Text(G2CCopy.tripPassTitle(meLocale), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                        Text(G2CCopy.tripPassSyncOnlyBadge(meLocale), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                        Text(G2CCopy.tripPassPolicyNotice(meLocale), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                TextButton(onClick = { open(Page.USAGE) }, modifier = Modifier.heightIn(min = 48.dp)) { Text(G2CCopy.meCheckUsage(meLocale)) }
                TextButton(onClick = onSignedOut, modifier = Modifier.heightIn(min = 48.dp)) { Text(G2CCopy.meSignOut(meLocale)) }
            }
            Page.CARDS -> WalletPage(api,language,store,{ cardCount = it },::back)
            Page.INVITE -> MeDetail(t("Invitation","邀请"),language,::back) { key(nickname) { InvitationPage(api,language,nickname,picker) } }
            Page.UNDERSTANDING -> MeDetail(t("Me","我的"),language,::back) {
                if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
                MeSurface { StoryText(profile,profileError,story,language,false) }
                MeRow(t("Edit profile","编辑个人资料"),Icons.Default.Edit) { open(Page.PROFILE) }
                MeRow(t("Privacy & memory","隐私与记忆"),Icons.Default.Lock) { open(Page.PRIVACY) }
                TextButton(enabled = !busy,onClick = { refresh++ }) { Text(t("Refresh","刷新")) }
            }
            Page.PROFILE, Page.AVATAR -> {
                val picture = page == Page.AVATAR
                MeDetail(if (picture) t("Avatar","头像") else t("Profile","个人资料"),language,::back) {
                    val error = if (picture) avatarError else profileError
                    when {
                        busy -> LinearProgressIndicator(Modifier.fillMaxWidth())
                        error != null -> {
                            Text(error.message(language))
                            OutlinedButton(onClick = { refresh++ }) { Text(t("Reload","重新读取")) }
                        }
                        picture -> AvatarPanel(api,language,avatar) { avatar = it }
                        else -> profile?.let { current -> ProfilePanel(api,language,current,::invitationSource) { profile = it } }
                    }
                }
            }
            Page.PRIVACY -> MeDetail(t("Privacy & memory","隐私与记忆"),language,::back) {
                MeSurface {
                    PrivacyPanel(api, language) { withdrawn ->
                        if (withdrawn == ConsentKind.MEMORY) story = null
                    }
                }
                MeRow(t("AI processing & settings","AI 处理与设置"),Icons.Default.Settings) { nav.open(AppDestination.Settings) }
            }
            Page.FEEDBACK -> MeDetail(t("Feedback","反馈"),language,::back) {
                FeedbackPanel(api,language,mid,::back)
            }
            Page.USAGE -> MeDetail(t("Usage","用量"),language,::back) { UsagePanel(api,language) }
        }
    }
}

@Composable
internal fun MeSurface(onClick: (() -> Unit)? = null,content: @Composable ColumnScope.() -> Unit) {
    val shape = RoundedCornerShape(23.dp)
    Column(Modifier.fillMaxWidth().clip(shape).background(MaterialTheme.colorScheme.surface.copy(alpha = 0.79f))
        .border(1.dp,MaterialTheme.colorScheme.surface,shape)
        .then(if (onClick == null) Modifier else Modifier.clickable(onClick = onClick)).padding(18.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),content = content)
}

@Composable
private fun MeRow(title: String,icon: ImageVector,badge: String? = null,click: () -> Unit) {
    MeSurface(click) {
        Row(verticalAlignment = Alignment.CenterVertically,horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Icon(icon,null,tint = MaterialTheme.colorScheme.primary)
            Text(title,Modifier.weight(1f),style = MaterialTheme.typography.titleMedium,fontWeight = FontWeight.Bold)
            if (badge != null) Text(badge,color = MaterialTheme.colorScheme.onSurfaceVariant)
            Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight,null)
        }
    }
}

@Composable
internal fun MeDetail(title: String,language: String,back: () -> Unit,content: @Composable ColumnScope.() -> Unit) {
    val scroll = key(title) { rememberScrollState() }
    Column(Modifier.fillMaxSize().verticalScroll(scroll).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Row(Modifier.fillMaxWidth(),verticalAlignment = Alignment.CenterVertically) {
            FilledTonalIconButton(onClick = back, modifier = Modifier.size(48.dp)) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack,G2CCopy.backButton(G2CLocale.normalize(language)))
            }
            Text(title,Modifier.padding(start = 12.dp),style = MaterialTheme.typography.headlineMedium,fontWeight = FontWeight.Bold)
        }
        content()
        Spacer(Modifier.height(16.dp))
    }
}
