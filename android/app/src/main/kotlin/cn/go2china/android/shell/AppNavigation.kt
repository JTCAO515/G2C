package cn.go2china.android.shell

import androidx.compose.runtime.*

internal enum class AppDestination {
    Trips, Toolkit, Me, Lio, Settings, Account, Help, Translate, Scan, Ride, Transport, Nearby, Roadbook,
}

/** Today opens an existing page over Trips, independent of Toolkit's six home shortcuts. */
internal enum class TodayTool(val zh: String, val en: String) {
    Ride("打车", "Ride"), Metro("地铁", "Metro"), Cards("出示卡", "Show card"),
    Face("翻译", "Translate"), Translate("翻译", "Translate"),
    Nearby("附近", "Nearby"), Scan("扫一扫", "Scan"), Roadbook("路书", "Roadbook");

    fun title(chinese: Boolean) = if (chinese) zh else en
}

/** Created once per authenticated session. Only the composer may consume a cross-page draft. */
@Stable
internal class AppNavigation(val isProbe: Boolean = false, private val navigate: (AppDestination) -> Unit) {
    var todayTool by mutableStateOf<TodayTool?>(null)
        private set

    fun openToday(tool: TodayTool) {
        if (todayTool == null) todayTool = tool
    }

    fun takeTodayTool(): TodayTool? = todayTool.also { todayTool = null }

    var lioDraft by mutableStateOf<String?>(null)
        private set
    var tool by mutableStateOf<AppDestination?>(null)
        private set
    var feedbackMessageId by mutableStateOf<String?>(null)
        private set
    var privacyRequested by mutableStateOf(false)
        private set
    var remindersRequested by mutableStateOf(false)
        private set
    var appLinkToolSlug by mutableStateOf<String?>(null)
        private set
    var appLinkVenueSlug by mutableStateOf<String?>(null)
        private set
    var appLinkWalletSection by mutableStateOf<String?>(null)
        private set
    var appLinkSharedTripSlug by mutableStateOf<String?>(null)
        private set
    var canSendToLio by mutableStateOf(isProbe)
        internal set
    internal var fullScreenCount by mutableIntStateOf(0)

    fun open(destination: AppDestination) {
        todayTool = null
        when (destination) {
            AppDestination.Translate, AppDestination.Scan, AppDestination.Ride, AppDestination.Transport,
            AppDestination.Nearby, AppDestination.Roadbook -> {
                tool = destination
                navigate(if (destination == AppDestination.Roadbook) AppDestination.Trips else AppDestination.Toolkit)
            }
            else -> navigate(destination)
        }
    }

    fun ask(text: String) {
        lioDraft = text
        open(AppDestination.Lio)
    }

    fun feedback(messageId: String) {
        feedbackMessageId = messageId
        open(AppDestination.Me)
    }

    fun privacy() {
        privacyRequested = true
        open(AppDestination.Me)
    }

    fun reminders() {
        remindersRequested = true
        open(AppDestination.Trips)
    }

    fun openToolSlug(slug: String) {
        appLinkToolSlug = slug
        open(AppDestination.Toolkit)
    }

    fun openVenueGuide(venueSlug: String) {
        appLinkVenueSlug = venueSlug
        open(AppDestination.Toolkit)
    }

    fun openWalletSection(section: String) {
        appLinkWalletSection = section
        open(AppDestination.Me)
    }

    fun openSharedTrip(shareSlug: String) {
        appLinkSharedTripSlug = shareSlug
        open(AppDestination.Trips)
    }

    fun consumeFeedback() { feedbackMessageId = null }
    fun consumePrivacy() { privacyRequested = false }
    fun consumeReminders() { remindersRequested = false }
    fun consumeDraft() { lioDraft = null }
    fun consumeTool() { tool = null }
    fun consumeAppLinkToolSlug() { appLinkToolSlug = null }
    fun consumeAppLinkVenueSlug() { appLinkVenueSlug = null }
    fun consumeAppLinkWalletSection() { appLinkWalletSection = null }
    fun consumeAppLinkSharedTripSlug() { appLinkSharedTripSlug = null }
}

internal val LocalAppNavigation = staticCompositionLocalOf<AppNavigation> { error("Missing app navigation") }

@Composable
internal fun ImmersivePage() {
    val nav = LocalAppNavigation.current
    DisposableEffect(nav) {
        nav.fullScreenCount++
        onDispose { nav.fullScreenCount-- }
    }
}
