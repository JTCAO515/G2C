package cn.go2china.android

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.view.Window
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.MainThread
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
import cn.go2china.android.hk.me.OfflineArtifactCleaner
import cn.go2china.android.hk.trips.ReminderRouteQueue
import cn.go2china.android.hk.trips.ReminderSchedulerHost
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.AppNavigation
import cn.go2china.android.shell.LocalAppNavigation

internal fun protectSession(window: Window) {
    window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
}

private val introShown = AtomicBoolean(false)

internal enum class StartupRoute { INTRO, RESTORING, CONTENT }

internal fun resolveStartupRoute(introVisible: Boolean, restorePending: Boolean): StartupRoute = when {
    introVisible -> StartupRoute.INTRO
    restorePending -> StartupRoute.RESTORING
    else -> StartupRoute.CONTENT
}

/**
 * Coordinates one-shot startup session restore for a ViewModel-backed session holder.
 * Starts with [restorePending] set to `true` so `SessionHost` only reads snapshot state during
 * composition and blocks `HkAuthScreen` / `session.begin()` on warm reopen (`introShown == true`)
 * or deep-link launches until restore completes on the main thread or is explicitly cancelled.
 *
 * Disk/Keystore I/O runs exclusively on [ioExecutor]; all `HkSession` state transitions and
 * gate releases run on [mainExecutor] so Compose never observes a torn `restoring=false && client=null`
 * frame and configuration changes cancelling `LaunchedEffect` cannot drop completion.
 */
internal class StartupRestoreCoordinator(
    private val session: HkSession,
    private val restore: () -> SessionRestoreResult,
    private val ioExecutor: (() -> Unit) -> Unit,
    private val mainExecutor: (() -> Unit) -> Unit,
    private val clearExpired: (Long) -> Unit = { ticket ->
        val storageTicket = session.reservePersistedClearIfUnauthenticated(ticket)
        if (storageTicket != null) {
            ioExecutor { session.clearPersistedForTicket(storageTicket, null) }
        }
    },
) {
    private var started = false
    @Volatile private var cancelled = false
    private var finished = false
    private var pendingTicket: Long? = null
    private var restorePendingState by mutableStateOf(true)

    /** Read-only Compose state indicating the startup restore gate is still held. */
    val restorePending: Boolean
        get() = restorePendingState

    @MainThread
    private fun finish() {
        pendingTicket = null
        finished = true
        restorePendingState = false
    }

    /**
     * Claims and dispatches startup restore at most once from the main thread (outside composition,
     * e.g. `LaunchedEffect`). Safe across recompositions and configuration changes.
     */
    @MainThread
    fun startIfNeeded() {
        if (started || cancelled || finished) return
        started = true
        val ticket = session.beginRestore()
        if (ticket == null) {
            finish()
            return
        }
        pendingTicket = ticket
        try {
            ioExecutor { runRestoreIo(ticket) }
        } catch (_: RejectedExecutionException) {
            // Holder executor is already shut down; fail closed into sign-in instead of hanging.
            session.completeRestore(
                ticket,
                SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.STORAGE_ERROR),
                clearPersistedOnFailure = false,
            )
            finish()
        }
    }

    /**
     * Cancels startup restore immediately on the main thread and releases the gate so the user
     * can leave `RestoringSessionStage` even before `LaunchedEffect` has fired.
     */
    @MainThread
    fun cancel() {
        cancelled = true
        finish()
    }

    private fun runRestoreIo(ticket: Long) {
        if (cancelled || session.currentGeneration() != ticket) {
            postToMain { finishIfCurrent(ticket) }
            return
        }
        val restored = try {
            restore()
        } catch (_: RuntimeException) {
            SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.STORAGE_ERROR)
        }
        postToMain { completeOnMain(ticket, restored) }
    }

    private fun postToMain(task: () -> Unit) {
        try {
            mainExecutor(task)
        } catch (_: RejectedExecutionException) {
            // Main dispatcher unavailable during teardown.
        }
    }

    @MainThread
    private fun finishIfCurrent(ticket: Long) {
        if (!finished && pendingTicket == ticket) {
            finish()
        }
    }

    @MainThread
    private fun completeOnMain(ticket: Long, restored: SessionRestoreResult) {
        if (cancelled || finished || pendingTicket != ticket || session.currentGeneration() != ticket) {
            finishIfCurrent(ticket)
            return
        }
        try {
            val completed = session.completeRestore(ticket, restored, clearPersistedOnFailure = false)
            if (!completed &&
                restored is SessionRestoreResult.Restored &&
                session.restoreFailure == SessionRestoreResult.FailureReason.EXPIRED
            ) {
                try {
                    clearExpired(ticket)
                } catch (_: RejectedExecutionException) {
                    // Fail closed without leaving the gate stuck on RESTORING.
                }
            }
        } finally {
            finish()
        }
    }
}

/** Owns the `hk` session with encrypted persistence; onCleared releases memory without wiping Keystore. */
private class HkPersistentSessionHolder(appContext: Context) : ViewModel() {
    val sessionStore = EncryptedSessionStore.forApp(appContext.noBackupFilesDir)
    val wakeStore = WakeReceiptStore.forApp(appContext)
    val session = HkSession(
        sessionStore = sessionStore,
        wakeReceiptStore = wakeStore,
        wakeEnvironment = "hk",
        eraseWakeOnSignOut = true,
        providerAdapters = HkSignInProviderRegistry.adapters,
        enforceAppleWithGoogle = cn.go2china.android.BuildConfig.DEBUG,
    )
    private val mainHandler = Handler(Looper.getMainLooper())
    private val cleanupExecutor = Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable, "g2c-hk-session-io").apply { isDaemon = true }
    }
    private val restoreCoordinator = StartupRestoreCoordinator(
        session = session,
        restore = { sessionStore.restore() },
        ioExecutor = { task -> cleanupExecutor.execute(task) },
        mainExecutor = { task -> mainHandler.post(task) },
    )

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

    val restorePending: Boolean
        get() = restoreCoordinator.restorePending

    @MainThread
    fun startRestoreIfNeeded() = restoreCoordinator.startIfNeeded()

    @MainThread
    fun cancelStartupRestoreAndSignOut(): Pair<Long, String?> {
        restoreCoordinator.cancel()
        return session.detachForAsyncSignOut(markExpired = false)
    }

    override fun onCleared() {
        restoreCoordinator.cancel()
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
    // Read-only gate: stays true from holder creation until main-thread completion or cancellation,
    // blocking HkAuthScreen / session.begin() without mutating Snapshot state during composition.
    val restorePending = holder.restorePending
    val consumeAppLink = LocalConsumeAppLink.current
    var lastScope by remember { mutableStateOf(session.client?.scope) }

    fun clearAccountArtifacts(oldScope: String?, ticket: Long? = null) {
        HkActiveSessionRegistry.clear()
        ReminderRouteQueue.shared.clear()
        consumeAppLink()
        if (ticket != null || oldScope != null) {
            holder.scheduleIo {
                if (ticket != null) session.clearPersistedForTicket(ticket, oldScope)
                if (oldScope != null) {
                    hkReminderScheduler(appContext).cancelAllForAccount(oldScope)
                    if (session.client?.scope != oldScope) {
                        OfflineArtifactCleaner.purgeAccountArtifacts(
                            noBackupDir = appContext.noBackupFilesDir,
                            cacheDir = appContext.cacheDir,
                            accountScope = oldScope,
                            deleteSharedPreferences = { name -> appContext.deleteSharedPreferences(name) },
                        )
                    }
                }
            }
        }
    }

    fun signOutAndCleanup() {
        val (ticket, detachedScope) = holder.cancelStartupRestoreAndSignOut()
        val oldScope = detachedScope ?: lastScope
        lastScope = null
        clearAccountArtifacts(oldScope, ticket)
    }

    // Begin and dispatch startup restore outside composition; disk/Keystore I/O stays off main thread.
    LaunchedEffect(holder) {
        holder.startRestoreIfNeeded()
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
    when (resolveStartupRoute(introVisible = intro.value, restorePending = restorePending)) {
        StartupRoute.INTRO -> {
            WelcomeIntro(language == "zh", language) { intro.value = false }
            return
        }
        StartupRoute.RESTORING -> {
            RestoringSessionStage(language, ::signOutAndCleanup)
            return
        }
        StartupRoute.CONTENT -> Unit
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
                HomeHeader(language == "zh", null, false, changeLanguage, languageCode = language)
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
    if (help.value) SupportOverlay(language == "zh", null, language = language) { help.value = false }
}
