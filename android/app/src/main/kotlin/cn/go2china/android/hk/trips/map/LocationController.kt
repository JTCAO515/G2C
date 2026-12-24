package cn.go2china.android.hk.trips.map

/**
 * TF105 105.1e location consent gate & full state machine.
 *
 * Mirrors iOS `LioLocationConsent` (`G2CLocationConsentEnabled`) + `LioTripsMapLocationGate`:
 * - When [LocationConsentFeature.INFO_KEY] is enabled (default true in this screen), NO OS runtime
 *   permission request and NO `LocationManager` call may happen before explicit in-app consent.
 * - Every async callback carries a [RequestToken] bound to account scope, session liveness, and
 *   consent revision; stale callbacks after withdrawal, logout, or account switch are dropped.
 * - Never fabricates coordinates on denial, disabled services, unavailable providers, or probe mode.
 */
internal object LocationConsentFeature {
    const val INFO_KEY = "G2CLocationConsentEnabled"
    const val DEFAULT_ENABLED = true

    fun isEnabled(flagValue: String?): Boolean = flagValue?.equals("YES", ignoreCase = true) == true ||
        flagValue?.equals("true", ignoreCase = true) == true
}

internal enum class LocationPermissionStatus {
    Granted,
    NotAsked,
    Denied,
    PermanentlyDenied,
}

internal enum class WithdrawalIssue {
    PendingRemoval,
    NotSaved,
}

internal sealed interface StoredLocationConsent {
    data object Off : StoredLocationConsent
    data class Allowed(val allowedAtEpochMillis: Long) : StoredLocationConsent
    data object PendingRemoval : StoredLocationConsent
}

internal enum class ConsentWriteResult {
    Saved,
    Failed,
}

internal enum class ConsentWithdrawalResult {
    Cleared,
    PendingRemoval,
    NotSaved,
}

/**
 * Optional account-scoped persistence hook (wired in Wave 2 for `hk`; in-memory only for `hkProbe` / tests).
 */
internal interface LocationConsentStore {
    fun read(scope: String): StoredLocationConsent
    fun saveAllowed(scope: String, allowedAtEpochMillis: Long): ConsentWriteResult
    fun withdraw(scope: String): ConsentWithdrawalResult
    fun eraseForAccountDeletion(scope: String): Boolean
}

internal class InMemoryLocationConsentStore : LocationConsentStore {
    private val records = mutableMapOf<String, StoredLocationConsent>()

    override fun read(scope: String): StoredLocationConsent = records[scope] ?: StoredLocationConsent.Off

    override fun saveAllowed(scope: String, allowedAtEpochMillis: Long): ConsentWriteResult {
        records[scope] = StoredLocationConsent.Allowed(allowedAtEpochMillis)
        return ConsentWriteResult.Saved
    }

    override fun withdraw(scope: String): ConsentWithdrawalResult {
        records.remove(scope)
        return ConsentWithdrawalResult.Cleared
    }

    override fun eraseForAccountDeletion(scope: String): Boolean {
        records.remove(scope)
        return true
    }
}

internal sealed interface TripLocationState {
    data object NotAsked : TripLocationState
    data object ConsentDeclined : TripLocationState
    data object PermissionDenied : TripLocationState
    data object PermissionPermanentlyDenied : TripLocationState
    data object LocationServicesDisabled : TripLocationState
    data class Unavailable(val reason: UnavailableReason = UnavailableReason.ProviderUnavailable) : TripLocationState
    data object Locating : TripLocationState

    /** Raw device GPS coordinates (WGS-84 on Android LocationManager). Never mutated or faked. */
    data class Resolved(
        val latitude: Double,
        val longitude: Double,
        val accuracyMeters: Float,
        val crs: String = "WGS-84",
    ) : TripLocationState {
        init {
            require(latitude.isFinite() && latitude in -90.0..90.0) { "Invalid latitude" }
            require(longitude.isFinite() && longitude in -180.0..180.0) { "Invalid longitude" }
            require(accuracyMeters.isFinite() && accuracyMeters >= 0f) { "Invalid accuracy" }
        }
    }

    enum class UnavailableReason {
        ProbeOffline,
        NoProvider,
        ProviderUnavailable,
        TimedOut,
        InvalidFix,
        SessionEnded,
        ConsentStorageUnavailable,
    }
}

/** Platform boundary for checking/requesting permissions and a single on-device location fix. */
internal interface TripLocationHost {
    val isProbe: Boolean
    fun permissionStatus(): LocationPermissionStatus
    fun areLocationServicesEnabled(): Boolean
    fun requestPermission(callback: (LocationPermissionStatus) -> Unit)
    fun requestSingleFix(
        onFix: (latitude: Double, longitude: Double, accuracyMeters: Float) -> Unit,
        onUnavailable: (TripLocationState.UnavailableReason) -> Unit,
    )
    fun cancelPending()
    fun openAppSettings(): Boolean
}

/** Offline rehearsal scenarios for `hkProbe` (strictly zero fake coordinates). */
internal enum class ProbeLocationScenario(val zh: String, val en: String) {
    UnavailableOffline("无网模拟（定位不可用）", "Offline demo (location unavailable)"),
    PermissionDenied("演练：系统权限拒绝", "Rehearse: permission denied"),
    PermanentlyDenied("演练：永久拒绝需去设置", "Rehearse: permanently denied"),
    ServicesDisabled("演练：系统定位服务关闭", "Rehearse: location services off"),
    ProviderUnavailable("演练：无可用定位信号", "Rehearse: no location provider"),
    TimedOut("演练：定位超时", "Rehearse: location timed out"),
}

/**
 * Safe zero-permission host used by `hkProbe`.
 * Never invokes Android `LocationManager`, never requests permissions, never opens Settings,
 * and never emits fake coordinates.
 */
internal class ProbeTripLocationHost(
    var scenario: ProbeLocationScenario = ProbeLocationScenario.UnavailableOffline,
) : TripLocationHost {
    override val isProbe: Boolean = true

    override fun permissionStatus(): LocationPermissionStatus = when (scenario) {
        ProbeLocationScenario.PermissionDenied -> LocationPermissionStatus.Denied
        ProbeLocationScenario.PermanentlyDenied -> LocationPermissionStatus.PermanentlyDenied
        ProbeLocationScenario.ServicesDisabled,
        ProbeLocationScenario.ProviderUnavailable,
        ProbeLocationScenario.TimedOut,
        ProbeLocationScenario.UnavailableOffline,
        -> LocationPermissionStatus.Granted
    }

    override fun areLocationServicesEnabled(): Boolean = scenario != ProbeLocationScenario.ServicesDisabled

    override fun requestPermission(callback: (LocationPermissionStatus) -> Unit) {
        callback(permissionStatus())
    }

    override fun requestSingleFix(
        onFix: (latitude: Double, longitude: Double, accuracyMeters: Float) -> Unit,
        onUnavailable: (TripLocationState.UnavailableReason) -> Unit,
    ) {
        val reason = when (scenario) {
            ProbeLocationScenario.UnavailableOffline -> TripLocationState.UnavailableReason.ProbeOffline
            ProbeLocationScenario.ProviderUnavailable -> TripLocationState.UnavailableReason.NoProvider
            ProbeLocationScenario.TimedOut -> TripLocationState.UnavailableReason.TimedOut
            ProbeLocationScenario.PermissionDenied,
            ProbeLocationScenario.PermanentlyDenied,
            ProbeLocationScenario.ServicesDisabled,
            -> TripLocationState.UnavailableReason.ProbeOffline
        }
        onUnavailable(reason)
    }

    override fun cancelPending() = Unit

    override fun openAppSettings(): Boolean = false
}

internal data class LocationRequestToken(
    val accountScope: String?,
    val consentRevision: Int,
    val requestId: Long,
)

internal class TripLocationController(
    private var host: TripLocationHost,
    private val consentFeatureEnabled: Boolean = LocationConsentFeature.DEFAULT_ENABLED,
    private val store: LocationConsentStore? = null,
    accountScope: String? = null,
    private var isSessionCurrent: () -> Boolean = { true },
    private val clock: () -> Long = System::currentTimeMillis,
    private val onStateChanged: (TripLocationState) -> Unit = {},
) {
    var accountScope: String? = accountScope
        private set

    var state: TripLocationState = TripLocationState.NotAsked
        private set

    var consentAllowed: Boolean = false
        private set

    var consentRevision: Int = 0
        private set

    var consentPromptVisible: Boolean = false
        private set

    var withdrawalIssue: WithdrawalIssue? = null
        private set

    private var nextRequestId: Long = 0L
    private var activeToken: LocationRequestToken? = null
    private var awaitingPermission: Boolean = false

    /** In probe mode, always enforce the in-app consent sheet regardless of build flag. */
    val requiresConsent: Boolean get() = consentFeatureEnabled || host.isProbe

    val showsUserDot: Boolean
        get() = isSessionCurrent() &&
            (!requiresConsent || consentAllowed) &&
            state is TripLocationState.Resolved

    init {
        loadStoredConsent()
    }

    fun attachHost(newHost: TripLocationHost) {
        if (host !== newHost) {
            host.cancelPending()
            activeToken = null
            awaitingPermission = false
            host = newHost
            if (state == TripLocationState.Locating) {
                transition(TripLocationState.NotAsked)
            }
        }
    }

    /** Rebinds to a new account/session incarnation, wiping prior consent, fixes, and in-flight requests. */
    fun resetForSession(newScope: String?, sessionCurrent: () -> Boolean) {
        host.cancelPending()
        activeToken = null
        awaitingPermission = false
        consentAllowed = false
        consentRevision += 1
        consentPromptVisible = false
        withdrawalIssue = null
        accountScope = newScope
        isSessionCurrent = sessionCurrent
        transition(TripLocationState.NotAsked)
        loadStoredConsent()
    }

    /** Entry point for the "Locate me" button. */
    fun onLocateRequested() {
        if (!isSessionCurrent()) {
            expireSession()
            return
        }
        if (requiresConsent && !consentAllowed) {
            host.cancelPending()
            activeToken = null
            awaitingPermission = false
            consentPromptVisible = true
            return
        }
        if (withdrawalIssue != null && requiresConsent) {
            transition(TripLocationState.Unavailable(TripLocationState.UnavailableReason.ConsentStorageUnavailable))
            return
        }
        proceedWithPermissionAndFix()
    }

    /** User tapped "Allow location" in the in-app consent sheet. */
    fun allowConsentAndLocate() {
        if (!isSessionCurrent()) {
            expireSession()
            return
        }
        consentPromptVisible = false
        if (withdrawalIssue != null) {
            transition(TripLocationState.Unavailable(TripLocationState.UnavailableReason.ConsentStorageUnavailable))
            return
        }
        val scope = accountScope
        if (store != null && scope != null) {
            if (store.saveAllowed(scope, clock()) != ConsentWriteResult.Saved) {
                consentAllowed = false
                consentRevision += 1
                transition(TripLocationState.Unavailable(TripLocationState.UnavailableReason.ConsentStorageUnavailable))
                return
            }
        }
        consentAllowed = true
        consentRevision += 1
        proceedWithPermissionAndFix()
    }

    /** User tapped "Not now" or dismissed the in-app consent sheet. */
    fun declineConsent() {
        consentPromptVisible = false
        host.cancelPending()
        activeToken = null
        awaitingPermission = false
        consentAllowed = false
        consentRevision += 1
        transition(TripLocationState.ConsentDeclined)
    }

    /** Immediately stops location reads and clears any resolved fix, even if disk removal fails. */
    fun withdrawConsent() {
        consentPromptVisible = false
        host.cancelPending()
        activeToken = null
        awaitingPermission = false
        consentAllowed = false
        consentRevision += 1
        val scope = accountScope
        withdrawalIssue = if (store != null && scope != null && isSessionCurrent()) {
            when (store.withdraw(scope)) {
                ConsentWithdrawalResult.Cleared -> null
                ConsentWithdrawalResult.PendingRemoval -> WithdrawalIssue.PendingRemoval
                ConsentWithdrawalResult.NotSaved -> WithdrawalIssue.NotSaved
            }
        } else {
            null
        }
        transition(TripLocationState.ConsentDeclined)
    }

    /**
     * Cancel active hardware location reads on `ON_PAUSE` without dropping an in-flight OS
     * runtime permission dialog (e.g., translucent permission sheets on HyperOS emit `ON_PAUSE`
     * instead of `ON_STOP`).
     */
    fun onHostPaused() {
        if (awaitingPermission && isSessionCurrent()) return
        cancelPendingForLifecycle()
    }

    /** Cancel in-flight reads when going to background or leaving the map screen. */
    fun cancelPendingForLifecycle() {
        host.cancelPending()
        activeToken = null
        awaitingPermission = false
        if (state == TripLocationState.Locating) {
            transition(TripLocationState.NotAsked)
        }
    }

    fun openAppSettings(): Boolean {
        if (host.isProbe || !isSessionCurrent()) return false
        return host.openAppSettings()
    }

    private fun proceedWithPermissionAndFix() {
        val token = beginRequest()
        when (host.permissionStatus()) {
            LocationPermissionStatus.Granted -> startFixIfServicesEnabled(token)
            LocationPermissionStatus.NotAsked -> {
                transition(TripLocationState.Locating)
                awaitingPermission = true
                host.requestPermission { status ->
                    if (!isTokenCurrent(token)) return@requestPermission
                    awaitingPermission = false
                    when (status) {
                        LocationPermissionStatus.Granted -> startFixIfServicesEnabled(token)
                        LocationPermissionStatus.Denied -> {
                            activeToken = null
                            transition(TripLocationState.PermissionDenied)
                        }
                        LocationPermissionStatus.PermanentlyDenied -> {
                            activeToken = null
                            transition(TripLocationState.PermissionPermanentlyDenied)
                        }
                        LocationPermissionStatus.NotAsked -> {
                            activeToken = null
                            transition(TripLocationState.PermissionDenied)
                        }
                    }
                }
            }
            LocationPermissionStatus.Denied -> {
                transition(TripLocationState.Locating)
                awaitingPermission = true
                host.requestPermission { status ->
                    if (!isTokenCurrent(token)) return@requestPermission
                    awaitingPermission = false
                    when (status) {
                        LocationPermissionStatus.Granted -> startFixIfServicesEnabled(token)
                        LocationPermissionStatus.PermanentlyDenied -> {
                            activeToken = null
                            transition(TripLocationState.PermissionPermanentlyDenied)
                        }
                        LocationPermissionStatus.Denied, LocationPermissionStatus.NotAsked -> {
                            activeToken = null
                            transition(TripLocationState.PermissionDenied)
                        }
                    }
                }
            }
            LocationPermissionStatus.PermanentlyDenied -> {
                activeToken = null
                transition(TripLocationState.PermissionPermanentlyDenied)
            }
        }
    }

    private fun startFixIfServicesEnabled(token: LocationRequestToken) {
        if (!isTokenCurrent(token)) return
        if (!host.areLocationServicesEnabled()) {
            activeToken = null
            transition(TripLocationState.LocationServicesDisabled)
            return
        }
        transition(TripLocationState.Locating)
        host.requestSingleFix(
            onFix = { lat, lon, accuracy ->
                if (!isTokenCurrent(token)) return@requestSingleFix
                activeToken = null
                if (host.isProbe) {
                    // Defense in depth: probe must never show a resolved coordinate even with a misbehaving host.
                    transition(TripLocationState.Unavailable(TripLocationState.UnavailableReason.ProbeOffline))
                    return@requestSingleFix
                }
                if (!lat.isFinite() || lat !in -90.0..90.0 ||
                    !lon.isFinite() || lon !in -180.0..180.0 ||
                    !accuracy.isFinite() || accuracy < 0f
                ) {
                    transition(TripLocationState.Unavailable(TripLocationState.UnavailableReason.InvalidFix))
                    return@requestSingleFix
                }
                transition(TripLocationState.Resolved(lat, lon, accuracy))
            },
            onUnavailable = { reason ->
                if (!isTokenCurrent(token)) return@requestSingleFix
                activeToken = null
                transition(TripLocationState.Unavailable(reason))
            },
        )
    }

    private fun beginRequest(): LocationRequestToken {
        host.cancelPending()
        awaitingPermission = false
        nextRequestId += 1L
        return LocationRequestToken(accountScope, consentRevision, nextRequestId).also { activeToken = it }
    }

    private fun isTokenCurrent(token: LocationRequestToken): Boolean {
        if (!isSessionCurrent()) {
            expireSession()
            return false
        }
        return activeToken == token &&
            token.accountScope == accountScope &&
            (!requiresConsent || (consentAllowed && token.consentRevision == consentRevision))
    }

    private fun expireSession() {
        host.cancelPending()
        activeToken = null
        awaitingPermission = false
        consentAllowed = false
        consentRevision += 1
        consentPromptVisible = false
        transition(TripLocationState.Unavailable(TripLocationState.UnavailableReason.SessionEnded))
    }

    private fun loadStoredConsent() {
        val scope = accountScope ?: return
        val consentStore = store ?: return
        if (!isSessionCurrent()) return
        when (consentStore.read(scope)) {
            is StoredLocationConsent.Allowed -> {
                consentAllowed = true
                withdrawalIssue = null
            }
            StoredLocationConsent.PendingRemoval -> {
                consentAllowed = false
                withdrawalIssue = WithdrawalIssue.PendingRemoval
            }
            StoredLocationConsent.Off -> {
                consentAllowed = false
                withdrawalIssue = null
            }
        }
    }

    private fun transition(next: TripLocationState) {
        state = next
        onStateChanged(next)
    }
}
