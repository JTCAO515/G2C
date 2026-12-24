package cn.go2china.android

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.view.Window
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.atomic.AtomicBoolean
import cn.go2china.android.hk.auth.*
import cn.go2china.android.hk.trips.ReminderRouteQueue
import cn.go2china.android.hk.trips.ReminderSchedulerHost
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.AppNavigation
import cn.go2china.android.shell.LocalAppNavigation
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

internal fun protectSession(window: Window) {
    window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
}

private val introShown = AtomicBoolean(false)

/** Owns the `hk` session with encrypted persistence; onCleared releases memory without wiping Keystore. */
private class HkPersistentSessionHolder(appContext: Context) : ViewModel() {
    val sessionStore = EncryptedSessionStore.forApp(appContext.noBackupFilesDir)
    val wakeStore = WakeReceiptStore.forApp(appContext)
    val session = HkSession(
        sessionStore = sessionStore,
        wakeReceiptStore = wakeStore,
        wakeEnvironment = "hk",
        eraseWakeOnSignOut = true,
        providerAdapters = emptyMap(),
        enforceAppleWithGoogle = true,
    )
    private val cleanupExecutor = Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable, "g2c-hk-session-io").apply { isDaemon = true }
    }
    private val restoreStarted = AtomicBoolean(false)

    init {
        session.ioExecutor = ::scheduleIo
        ReminderSchedulerHost.factory = ::hkReminderScheduler
    }

    fun scheduleIo(task: () -> Unit) {
        try {
            cleanupExecutor.execute(task)
        } catch (_: RejectedExecutionException) {
            // Holder already cleared; memory is already detached.
        }
    }

    fun claimRestore(): Boolean = restoreStarted.compareAndSet(false, true)

    override fun onCleared() {
        HkActiveSessionRegistry.clear()
        session.releaseMemory()
        cleanupExecutor.shutdown()
    }
}

private class HkPersistentSessionFactory(
    private val appContext: Context,
) : ViewModelProvider.Factory {
    @Suppress("UNCHECKED_CAST")
    override fun <T : ViewModel> create(modelClass: Class<T>): T {
        require(modelClass == HkPersistentSessionHolder::class.java)
        return HkPersistentSessionHolder(appContext) as T
    }
}

@Composable
internal fun SessionHost(language: String, changeLanguage: () -> Unit) {
    val owner = LocalActivity.current as ComponentActivity
    val appContext = LocalContext.current.applicationContext
    val holder = remember(owner, appContext) {
        ViewModelProvider(owner, HkPersistentSessionFactory(appContext))[HkPersistentSessionHolder::class.java]
    }
    val session = holder.session
    var lastScope by remember { mutableStateOf(session.client?.scope) }

    fun clearAccountArtifacts(oldScope: String?, ticket: Long? = null) {
        HkActiveSessionRegistry.clear()
        ReminderRouteQueue.shared.clear()
        if (ticket != null || oldScope != null) {
            holder.scheduleIo {
                if (ticket != null) session.clearPersistedForTicket(ticket, oldScope)
                if (oldScope != null) hkReminderScheduler(appContext).cancelAllForAccount(oldScope)
            }
        }
    }

    fun signOutAndCleanup() {
        val (ticket, detachedScope) = session.detachForAsyncSignOut(markExpired = false)
        val oldScope = detachedScope ?: lastScope
        lastScope = null
        clearAccountArtifacts(oldScope, ticket)
    }

    // Never run Keystore or disk I/O on the main thread.
    LaunchedEffect(holder) {
        if (!holder.claimRestore()) return@LaunchedEffect
        val ticket = session.beginRestore() ?: return@LaunchedEffect
        val restored = withContext(Dispatchers.IO) { holder.sessionStore.restore() }
        val completed = session.completeRestore(ticket, restored, clearPersistedOnFailure = false)
        if (!completed && restored is SessionRestoreResult.Restored && session.restoreFailure == SessionRestoreResult.FailureReason.EXPIRED) {
            holder.scheduleIo { session.clearPersistedIfUnauthenticated(ticket) }
        }
    }

    // Sync active session registry and clean up notifications/routes on any sign-out, 401, or expiry.
    LaunchedEffect(session.client) {
        val active = session.client
        val previous = lastScope
        if (active != null) {
            if (previous != null && previous != active.scope) {
                clearAccountArtifacts(previous)
            }
            HkActiveSessionRegistry.set(active)
            lastScope = active.scope
        } else if (previous != null) {
            lastScope = null
            clearAccountArtifacts(previous)
        } else {
            HkActiveSessionRegistry.clear()
        }
    }

    HkSessionExpiry(session, clearPersistedOnDispose = false)

    val hasPendingDeepLink = LocalReminderRouteSignal.current > 0 || ReminderRouteQueue.shared.peek() != null
    val intro = remember {
        mutableStateOf(!introShown.getAndSet(true) && session.client == null && !hasPendingDeepLink)
    }
    LaunchedEffect(session.client, hasPendingDeepLink) {
        if (session.client != null || hasPendingDeepLink) intro.value = false
    }
    if (intro.value) {
        WelcomeIntro(language == "zh") { intro.value = false }
        return
    }

    val notificationPrefs = remember(appContext) {
        appContext.getSharedPreferences("g2c_hk_permissions", Context.MODE_PRIVATE)
    }
    val notificationPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { _ -> }

    val help = remember { mutableStateOf(false) }
    val navigation = remember { AppNavigation { if (it == AppDestination.Help) help.value = true } }
    HkWakeGate(
        session = session,
        language = language,
        header = {
            CompositionLocalProvider(LocalAppNavigation provides navigation) {
                HomeHeader(language == "zh", null, false, changeLanguage)
            }
        },
        onExpired = {
            val previousScope = lastScope
            lastScope = null
            if (!session.expired && session.client != null) {
                val (ticket, detachedScope) = session.detachForAsyncSignOut(markExpired = true)
                clearAccountArtifacts(detachedScope ?: previousScope, ticket)
            } else {
                clearAccountArtifacts(session.client?.scope ?: previousScope, null)
            }
        },
    ) {
        val activeClient = session.client
        if (activeClient != null) {
            LaunchedEffect(activeClient) {
                if (Build.VERSION.SDK_INT >= 33) {
                    val granted = appContext.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) ==
                        PackageManager.PERMISSION_GRANTED
                    if (!granted && !notificationPrefs.getBoolean("asked_post_notifications", false)) {
                        notificationPrefs.edit().putBoolean("asked_post_notifications", true).apply()
                        notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                    }
                }
            }
        }
        HkShell(activeClient, null, language, changeLanguage, ::signOutAndCleanup) { done ->
            HkAuthScreen(
                session = session,
                language = language,
                onHelp = { help.value = true },
                onSignedIn = done,
                onSignOut = ::signOutAndCleanup,
            )
        }
    }
    if (help.value) SupportOverlay(language == "zh", null) { help.value = false }
}
