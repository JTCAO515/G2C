package cn.go2china.android.hk.trips.map

import org.junit.Assert.*
import org.junit.Test

private class FakeLocationHost(
    override val isProbe: Boolean = false,
    var permission: LocationPermissionStatus = LocationPermissionStatus.NotAsked,
    var servicesEnabled: Boolean = true,
) : TripLocationHost {
    var permissionRequests = 0
    var fixRequests = 0
    var cancelCalls = 0
    var openSettingsCalls = 0
    var pendingPermCallback: ((LocationPermissionStatus) -> Unit)? = null
    var pendingFix: ((Double, Double, Float) -> Unit)? = null
    var pendingUnavailable: ((TripLocationState.UnavailableReason) -> Unit)? = null

    override fun permissionStatus(): LocationPermissionStatus = permission

    override fun areLocationServicesEnabled(): Boolean = servicesEnabled

    override fun requestPermission(callback: (LocationPermissionStatus) -> Unit) {
        permissionRequests += 1
        pendingPermCallback = callback
    }

    override fun requestSingleFix(
        onFix: (Double, Double, Float) -> Unit,
        onUnavailable: (TripLocationState.UnavailableReason) -> Unit,
    ) {
        fixRequests += 1
        pendingFix = onFix
        pendingUnavailable = onUnavailable
    }

    override fun cancelPending() {
        cancelCalls += 1
        pendingPermCallback = null
        pendingFix = null
        pendingUnavailable = null
    }

    override fun openAppSettings(): Boolean {
        openSettingsCalls += 1
        return !isProbe
    }
}

private class FailingConsentStore(var failSave: Boolean = false, var failWithdraw: ConsentWithdrawalResult = ConsentWithdrawalResult.Cleared) :
    LocationConsentStore {
    val saved = mutableMapOf<String, StoredLocationConsent>()
    override fun read(scope: String): StoredLocationConsent = saved[scope] ?: StoredLocationConsent.Off
    override fun saveAllowed(scope: String, allowedAtEpochMillis: Long): ConsentWriteResult {
        if (failSave) return ConsentWriteResult.Failed
        saved[scope] = StoredLocationConsent.Allowed(allowedAtEpochMillis)
        return ConsentWriteResult.Saved
    }
    override fun withdraw(scope: String): ConsentWithdrawalResult {
        if (failWithdraw != ConsentWithdrawalResult.Cleared) return failWithdraw
        saved.remove(scope)
        return ConsentWithdrawalResult.Cleared
    }
    override fun eraseForAccountDeletion(scope: String): Boolean {
        saved.remove(scope)
        return true
    }
}

class LocationControllerTest {
    @Test fun consentEnabledFlagMatchesG2CLocationConsentEnabledSemantics() {
        assertTrue(LocationConsentFeature.isEnabled("YES"))
        assertTrue(LocationConsentFeature.isEnabled("true"))
        assertFalse(LocationConsentFeature.isEnabled("NO"))
        assertFalse(LocationConsentFeature.isEnabled(null))
        assertFalse(LocationConsentFeature.isEnabled(""))
    }

    @Test fun neverRequestsSystemPermissionBeforeExplicitInAppConsent() {
        val host = FakeLocationHost()
        val controller = TripLocationController(host, consentFeatureEnabled = true, accountScope = "acct-a")

        controller.onLocateRequested()
        assertTrue(controller.consentPromptVisible)
        assertEquals(0, host.permissionRequests)
        assertEquals(0, host.fixRequests)
        assertEquals(TripLocationState.NotAsked, controller.state)

        // Declining keeps permission untouched and never shows user dot.
        controller.declineConsent()
        assertFalse(controller.consentPromptVisible)
        assertFalse(controller.consentAllowed)
        assertFalse(controller.showsUserDot)
        assertEquals(TripLocationState.ConsentDeclined, controller.state)
        assertEquals(0, host.permissionRequests)
        assertEquals(0, host.fixRequests)
    }

    @Test fun fullPermissionAndFixLifecycleCoversDeniedPermanentlyDeniedDisabledAndResolved() {
        val host = FakeLocationHost()
        val controller = TripLocationController(host, consentFeatureEnabled = true, accountScope = "acct-a")

        // 1. Allow consent -> OS denies permission once.
        controller.onLocateRequested()
        controller.allowConsentAndLocate()
        assertEquals(TripLocationState.Locating, controller.state)
        assertEquals(1, host.permissionRequests)
        host.permission = LocationPermissionStatus.Denied
        host.pendingPermCallback?.invoke(LocationPermissionStatus.Denied)
        assertEquals(TripLocationState.PermissionDenied, controller.state)
        assertFalse(controller.showsUserDot)

        // 2. Retry -> OS permanently denies -> settings hook allowed in hk.
        controller.onLocateRequested()
        host.permission = LocationPermissionStatus.PermanentlyDenied
        host.pendingPermCallback?.invoke(LocationPermissionStatus.PermanentlyDenied)
        assertEquals(TripLocationState.PermissionPermanentlyDenied, controller.state)
        assertTrue(controller.openAppSettings())
        assertEquals(1, host.openSettingsCalls)

        // 3. User enables permission in settings, but location services are off.
        host.permission = LocationPermissionStatus.Granted
        host.servicesEnabled = false
        controller.onLocateRequested()
        assertEquals(TripLocationState.LocationServicesDisabled, controller.state)
        assertEquals(0, host.fixRequests)

        // 4. Location services turned on -> locating -> resolved raw WGS-84 fix.
        host.servicesEnabled = true
        controller.onLocateRequested()
        assertEquals(TripLocationState.Locating, controller.state)
        assertEquals(1, host.fixRequests)
        host.pendingFix?.invoke(39.916527, 116.397128, 12.5f)
        val resolved = controller.state as TripLocationState.Resolved
        assertEquals(39.916527, resolved.latitude, 1e-6)
        assertEquals(116.397128, resolved.longitude, 1e-6)
        assertEquals(12.5f, resolved.accuracyMeters, 1e-4f)
        assertEquals("WGS-84", resolved.crs)
        assertTrue(controller.showsUserDot)
    }

    @Test fun invalidOrUnavailableFixNeverFabricatesCoordinatesAndKeepsSelection() {
        val stops = TripMap(listOf(
            TripMapPoint("s1", "Palace", 1, "北京", coordinate = TripMapCoordinate("116.397", "39.916", "GCJ-02")),
            TripMapPoint("s2", "Temple", 1, "北京", coordinate = TripMapCoordinate("116.407", "39.882", "GCJ-02")),
        )).inRange(MapRange.Trip)
        var selectedStopId: String? = "s2"

        val host = FakeLocationHost(permission = LocationPermissionStatus.Granted)
        val controller = TripLocationController(host, consentFeatureEnabled = false)
        controller.onLocateRequested()
        host.pendingFix?.invoke(Double.NaN, 116.39, 10f)
        assertEquals(TripLocationState.Unavailable(TripLocationState.UnavailableReason.InvalidFix), controller.state)
        assertEquals("s2", stops.preferred(selectedStopId)?.point?.id)

        controller.onLocateRequested()
        host.pendingFix?.invoke(39.91, 116.39, -5f)
        assertEquals(TripLocationState.Unavailable(TripLocationState.UnavailableReason.InvalidFix), controller.state)

        controller.onLocateRequested()
        host.pendingUnavailable?.invoke(TripLocationState.UnavailableReason.TimedOut)
        assertEquals(TripLocationState.Unavailable(TripLocationState.UnavailableReason.TimedOut), controller.state)
        assertFalse(controller.showsUserDot)
        assertEquals("s2", stops.preferred(selectedStopId)?.point?.id)
    }

    @Test fun withdrawalClearsFixAndDropsStaleInFlightCallbacks() {
        val host = FakeLocationHost(permission = LocationPermissionStatus.Granted)
        val controller = TripLocationController(host, consentFeatureEnabled = true, accountScope = "acct-a")

        controller.allowConsentAndLocate()
        val staleFix = requireNotNull(host.pendingFix)
        controller.withdrawConsent()
        assertFalse(controller.consentAllowed)
        assertFalse(controller.showsUserDot)
        assertEquals(TripLocationState.ConsentDeclined, controller.state)

        // Late callback from before withdrawal must be ignored completely.
        staleFix.invoke(39.91, 116.39, 8f)
        assertEquals(TripLocationState.ConsentDeclined, controller.state)
        assertFalse(controller.showsUserDot)
    }

    @Test fun accountSwitchAndSessionExpiryResetConsentAndDropLateCallbacks() {
        val store = InMemoryLocationConsentStore()
        var sessionAlive = true
        val host = FakeLocationHost(permission = LocationPermissionStatus.Granted)
        val controller = TripLocationController(
            host = host,
            consentFeatureEnabled = true,
            store = store,
            accountScope = "acct-a",
            isSessionCurrent = { sessionAlive },
        )

        controller.allowConsentAndLocate()
        val acctAFix = requireNotNull(host.pendingFix)
        // Switching to acct-b clears consent, cancels in-flight callback, and resets state.
        controller.resetForSession("acct-b") { sessionAlive }
        assertFalse(controller.consentAllowed)
        assertEquals(TripLocationState.NotAsked, controller.state)
        acctAFix.invoke(31.23, 121.47, 15f)
        assertEquals(TripLocationState.NotAsked, controller.state)

        // Re-allow on acct-b, then expire session while locating.
        controller.allowConsentAndLocate()
        val acctBFix = requireNotNull(host.pendingFix)
        sessionAlive = false
        acctBFix.invoke(31.23, 121.47, 15f)
        assertEquals(TripLocationState.Unavailable(TripLocationState.UnavailableReason.SessionEnded), controller.state)
        assertFalse(controller.consentAllowed)
        assertFalse(controller.showsUserDot)
    }

    @Test fun consentStoreFailuresStopAccessAndRecordWithdrawalIssue() {
        val store = FailingConsentStore(failSave = true)
        val host = FakeLocationHost(permission = LocationPermissionStatus.Granted)
        val controller = TripLocationController(host, consentFeatureEnabled = true, store = store, accountScope = "acct-a")

        controller.allowConsentAndLocate()
        assertFalse(controller.consentAllowed)
        assertEquals(
            TripLocationState.Unavailable(TripLocationState.UnavailableReason.ConsentStorageUnavailable),
            controller.state,
        )

        store.failSave = false
        store.failWithdraw = ConsentWithdrawalResult.NotSaved
        controller.allowConsentAndLocate()
        assertTrue(controller.consentAllowed)
        controller.withdrawConsent()
        assertFalse(controller.consentAllowed)
        assertEquals(WithdrawalIssue.NotSaved, controller.withdrawalIssue)
        assertEquals(TripLocationState.ConsentDeclined, controller.state)
        // Retry withdrawal succeeds once storage recovers.
        store.failWithdraw = ConsentWithdrawalResult.Cleared
        controller.withdrawConsent()
        assertNull(controller.withdrawalIssue)
    }

    @Test fun probeHostNeverRequestsRealLocationAndEnforcesConsentEvenWhenFlagOff() {
        val probe = ProbeTripLocationHost(ProbeLocationScenario.UnavailableOffline)
        val controller = TripLocationController(probe, consentFeatureEnabled = false)
        assertTrue(controller.requiresConsent)

        controller.onLocateRequested()
        assertTrue(controller.consentPromptVisible)
        controller.allowConsentAndLocate()
        assertEquals(TripLocationState.Unavailable(TripLocationState.UnavailableReason.ProbeOffline), controller.state)
        assertFalse(controller.openAppSettings())

        probe.scenario = ProbeLocationScenario.PermissionDenied
        controller.onLocateRequested()
        assertEquals(TripLocationState.PermissionDenied, controller.state)

        probe.scenario = ProbeLocationScenario.PermanentlyDenied
        controller.onLocateRequested()
        assertEquals(TripLocationState.PermissionPermanentlyDenied, controller.state)

        probe.scenario = ProbeLocationScenario.ServicesDisabled
        controller.onLocateRequested()
        assertEquals(TripLocationState.LocationServicesDisabled, controller.state)

        probe.scenario = ProbeLocationScenario.TimedOut
        controller.onLocateRequested()
        assertEquals(TripLocationState.Unavailable(TripLocationState.UnavailableReason.TimedOut), controller.state)

        // Defense in depth: even a misbehaving probe host emitting coordinates cannot become Resolved.
        val rogueProbeHost = FakeLocationHost(isProbe = true, permission = LocationPermissionStatus.Granted)
        val guarded = TripLocationController(rogueProbeHost, consentFeatureEnabled = true)
        guarded.allowConsentAndLocate()
        rogueProbeHost.pendingFix?.invoke(39.9, 116.4, 5f)
        assertEquals(TripLocationState.Unavailable(TripLocationState.UnavailableReason.ProbeOffline), guarded.state)
        assertFalse(guarded.showsUserDot)
    }

    @Test fun lifecycleCancelAbortsPendingLocateWithoutFabricatingFix() {
        val host = FakeLocationHost(permission = LocationPermissionStatus.Granted)
        val controller = TripLocationController(host, consentFeatureEnabled = true)
        controller.allowConsentAndLocate()
        assertEquals(TripLocationState.Locating, controller.state)
        val cancelledBefore = host.cancelCalls
        controller.cancelPendingForLifecycle()
        assertTrue(host.cancelCalls > cancelledBefore)
        assertEquals(TripLocationState.NotAsked, controller.state)
    }

    @Test fun pauseDuringPermissionDialogPreservesCallbackAndAutoLocatesWhenGranted() {
        val host = FakeLocationHost(permission = LocationPermissionStatus.NotAsked)
        val controller = TripLocationController(host, consentFeatureEnabled = true, accountScope = "acct-a")

        controller.onLocateRequested()
        controller.allowConsentAndLocate()
        assertEquals(TripLocationState.Locating, controller.state)
        assertEquals(1, host.permissionRequests)
        val permCb = requireNotNull(host.pendingPermCallback)
        val cancelsBeforePause = host.cancelCalls

        // HyperOS translucent GrantPermissionsActivity emits ON_PAUSE while waiting for user choice.
        controller.onHostPaused()
        assertEquals(cancelsBeforePause, host.cancelCalls)
        assertSame(permCb, host.pendingPermCallback)
        assertEquals(TripLocationState.Locating, controller.state)

        // Granting permission immediately triggers one foreground fix without a second tap.
        host.permission = LocationPermissionStatus.Granted
        permCb.invoke(LocationPermissionStatus.Granted)
        assertEquals(1, host.fixRequests)
        host.pendingFix?.invoke(39.918058, 116.397026, 15f)
        val resolved = controller.state as TripLocationState.Resolved
        assertEquals(39.918058, resolved.latitude, 1e-6)
        assertEquals(116.397026, resolved.longitude, 1e-6)
        assertTrue(controller.showsUserDot)

        // Once permission dialog has returned, a later ON_PAUSE cancels any active hardware fix.
        controller.onLocateRequested()
        assertEquals(2, host.fixRequests)
        val cancelsBeforeSecondPause = host.cancelCalls
        controller.onHostPaused()
        assertTrue(host.cancelCalls > cancelsBeforeSecondPause)
        assertEquals(TripLocationState.NotAsked, controller.state)
    }

    @Test fun pauseDuringPermissionDialogPreservesCallbackAndTransitionsToDeniedKeepingSelection() {
        val stops = TripMap(listOf(
            TripMapPoint("s1", "Palace", 1, "北京", coordinate = TripMapCoordinate("116.397", "39.916", "GCJ-02")),
            TripMapPoint("s2", "Temple", 1, "北京", coordinate = TripMapCoordinate("116.407", "39.882", "GCJ-02")),
        )).inRange(MapRange.Trip)
        val selectedStopId = "s2"
        val host = FakeLocationHost(permission = LocationPermissionStatus.NotAsked)
        val controller = TripLocationController(host, consentFeatureEnabled = true, accountScope = "acct-a")

        controller.allowConsentAndLocate()
        val permCb = requireNotNull(host.pendingPermCallback)
        val cancelsBeforePause = host.cancelCalls

        controller.onHostPaused()
        assertEquals(cancelsBeforePause, host.cancelCalls)

        host.permission = LocationPermissionStatus.Denied
        permCb.invoke(LocationPermissionStatus.Denied)
        assertEquals(TripLocationState.PermissionDenied, controller.state)
        assertEquals(0, host.fixRequests)
        assertFalse(controller.showsUserDot)
        assertEquals("s2", stops.preferred(selectedStopId)?.point?.id)
    }

    @Test fun pauseDuringHardwareFixImmediatelyCancelsRequest() {
        val host = FakeLocationHost(permission = LocationPermissionStatus.Granted)
        val controller = TripLocationController(host, consentFeatureEnabled = true, accountScope = "acct-a")

        controller.allowConsentAndLocate()
        assertEquals(TripLocationState.Locating, controller.state)
        assertEquals(1, host.fixRequests)
        val staleFix = requireNotNull(host.pendingFix)
        val cancelsBeforePause = host.cancelCalls

        controller.onHostPaused()
        assertTrue(host.cancelCalls > cancelsBeforePause)
        assertNull(host.pendingFix)
        assertEquals(TripLocationState.NotAsked, controller.state)

        // Late hardware fix delivered after pause must be ignored.
        staleFix.invoke(39.918058, 116.397026, 12f)
        assertEquals(TripLocationState.NotAsked, controller.state)
        assertFalse(controller.showsUserDot)
    }

    @Test fun stopDuringPermissionDialogCancelsAndDropsLateCallback() {
        val host = FakeLocationHost(permission = LocationPermissionStatus.NotAsked)
        val controller = TripLocationController(host, consentFeatureEnabled = true, accountScope = "acct-a")

        controller.allowConsentAndLocate()
        val stalePermCb = requireNotNull(host.pendingPermCallback)
        val cancelsBeforeStop = host.cancelCalls

        // ON_STOP always cancels even while waiting for the system permission dialog.
        controller.cancelPendingForLifecycle()
        assertTrue(host.cancelCalls > cancelsBeforeStop)
        assertNull(host.pendingPermCallback)
        assertEquals(TripLocationState.NotAsked, controller.state)

        // Late callback delivered after ON_STOP must not initiate a fix or change state.
        host.permission = LocationPermissionStatus.Granted
        stalePermCb.invoke(LocationPermissionStatus.Granted)
        assertEquals(0, host.fixRequests)
        assertEquals(TripLocationState.NotAsked, controller.state)
        assertFalse(controller.showsUserDot)
    }
}
