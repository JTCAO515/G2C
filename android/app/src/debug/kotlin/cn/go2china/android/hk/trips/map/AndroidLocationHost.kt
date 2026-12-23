package cn.go2china.android.hk.trips.map

import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.CancellationSignal
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import androidx.activity.ComponentActivity
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Android `LocationManager` adapter for `hk` (never instantiated in `hkProbe`).
 *
 * Wave 2 (`[R9-集成A]`) should declare `ACCESS_COARSE_LOCATION` and `ACCESS_FINE_LOCATION`
 * strictly in `android/app/src/hk/AndroidManifest.xml` (never in `hkProbe` or `main`).
 */
internal class AndroidTripLocationHost(
    private val activity: ComponentActivity,
    private val launchPermissionRequest: (onResult: (Map<String, Boolean>) -> Unit) -> Unit,
    private val timeoutMillis: Long = DEFAULT_TIMEOUT_MILLIS,
    override val isProbe: Boolean = false,
) : TripLocationHost {
    private val mainHandler = Handler(Looper.getMainLooper())
    private var cancellationSignal: CancellationSignal? = null
    private var legacyListener: LocationListener? = null
    private var timeoutRunnable: Runnable? = null
    private var askedBefore = false
    private var pendingPermissionCallback: ((LocationPermissionStatus) -> Unit)? = null

    private val locationManager: LocationManager?
        get() = if (isProbe) null else activity.getSystemService(Context.LOCATION_SERVICE) as? LocationManager

    override fun permissionStatus(): LocationPermissionStatus {
        if (isProbe) return LocationPermissionStatus.Denied
        if (hasAnyLocationPermission()) return LocationPermissionStatus.Granted
        val canShowRationale =
            activity.shouldShowRequestPermissionRationale(Manifest.permission.ACCESS_FINE_LOCATION) ||
                activity.shouldShowRequestPermissionRationale(Manifest.permission.ACCESS_COARSE_LOCATION)
        return when {
            !askedBefore && !canShowRationale -> LocationPermissionStatus.NotAsked
            canShowRationale -> LocationPermissionStatus.Denied
            else -> LocationPermissionStatus.PermanentlyDenied
        }
    }

    override fun areLocationServicesEnabled(): Boolean {
        if (isProbe) return false
        val lm = locationManager ?: return false
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            lm.isLocationEnabled
        } else {
            runCatching {
                lm.isProviderEnabled(LocationManager.GPS_PROVIDER) ||
                    lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER)
            }.getOrDefault(false)
        }
    }

    override fun requestPermission(callback: (LocationPermissionStatus) -> Unit) {
        if (isProbe) {
            callback(LocationPermissionStatus.Denied)
            return
        }
        if (hasAnyLocationPermission()) {
            callback(LocationPermissionStatus.Granted)
            return
        }
        askedBefore = true
        pendingPermissionCallback = callback
        launchPermissionRequest { results ->
            val cb = pendingPermissionCallback ?: return@launchPermissionRequest
            pendingPermissionCallback = null
            val granted = results[Manifest.permission.ACCESS_FINE_LOCATION] == true ||
                results[Manifest.permission.ACCESS_COARSE_LOCATION] == true ||
                hasAnyLocationPermission()
            if (granted) {
                cb(LocationPermissionStatus.Granted)
            } else {
                val showRationale =
                    activity.shouldShowRequestPermissionRationale(Manifest.permission.ACCESS_FINE_LOCATION) ||
                        activity.shouldShowRequestPermissionRationale(Manifest.permission.ACCESS_COARSE_LOCATION)
                cb(if (showRationale) LocationPermissionStatus.Denied else LocationPermissionStatus.PermanentlyDenied)
            }
        }
    }

    @SuppressLint("MissingPermission")
    override fun requestSingleFix(
        onFix: (latitude: Double, longitude: Double, accuracyMeters: Float) -> Unit,
        onUnavailable: (TripLocationState.UnavailableReason) -> Unit,
    ) {
        cancelPending()
        if (isProbe) {
            onUnavailable(TripLocationState.UnavailableReason.ProbeOffline)
            return
        }
        if (!hasAnyLocationPermission()) {
            onUnavailable(TripLocationState.UnavailableReason.ProviderUnavailable)
            return
        }
        val lm = locationManager ?: run {
            onUnavailable(TripLocationState.UnavailableReason.NoProvider)
            return
        }
        val provider = selectProvider(lm) ?: run {
            onUnavailable(TripLocationState.UnavailableReason.NoProvider)
            return
        }
        val completed = AtomicBoolean(false)
        fun finishFix(location: Location?) {
            if (!completed.compareAndSet(false, true)) return
            clearTimersAndHandles()
            if (location == null || !location.hasAccuracy()) {
                onUnavailable(TripLocationState.UnavailableReason.InvalidFix)
                return
            }
            onFix(location.latitude, location.longitude, location.accuracy)
        }
        fun finishUnavailable(reason: TripLocationState.UnavailableReason) {
            if (!completed.compareAndSet(false, true)) return
            clearTimersAndHandles()
            onUnavailable(reason)
        }
        val timeout = Runnable {
            cancelHardwareRequest()
            finishUnavailable(TripLocationState.UnavailableReason.TimedOut)
        }
        timeoutRunnable = timeout
        mainHandler.postDelayed(timeout, timeoutMillis)

        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                val signal = CancellationSignal()
                cancellationSignal = signal
                lm.getCurrentLocation(provider, signal, activity.mainExecutor) { loc ->
                    finishFix(loc)
                }
            } else {
                val listener = object : LocationListener {
                    override fun onLocationChanged(location: Location) {
                        finishFix(location)
                    }

                    @Deprecated("Deprecated in Java")
                    override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) = Unit

                    override fun onProviderEnabled(provider: String) = Unit

                    override fun onProviderDisabled(provider: String) {
                        finishUnavailable(TripLocationState.UnavailableReason.ProviderUnavailable)
                    }
                }
                legacyListener = listener
                @Suppress("DEPRECATION")
                lm.requestSingleUpdate(provider, listener, Looper.getMainLooper())
            }
        } catch (_: SecurityException) {
            finishUnavailable(TripLocationState.UnavailableReason.ProviderUnavailable)
        } catch (_: IllegalArgumentException) {
            finishUnavailable(TripLocationState.UnavailableReason.NoProvider)
        }
    }

    override fun cancelPending() {
        pendingPermissionCallback = null
        cancelHardwareRequest()
        clearTimersAndHandles()
    }

    override fun openAppSettings(): Boolean {
        if (isProbe) return false
        return try {
            val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                data = Uri.fromParts("package", activity.packageName, null)
            }
            activity.startActivity(intent)
            true
        } catch (_: ActivityNotFoundException) {
            false
        } catch (_: SecurityException) {
            false
        }
    }

    private fun hasAnyLocationPermission(): Boolean =
        activity.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
            activity.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED

    private fun selectProvider(lm: LocationManager): String? {
        val candidates = buildList {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                add(LocationManager.FUSED_PROVIDER)
            }
            add(LocationManager.GPS_PROVIDER)
            add(LocationManager.NETWORK_PROVIDER)
        }
        return candidates.firstOrNull { provider ->
            runCatching { lm.isProviderEnabled(provider) }.getOrDefault(false)
        }
    }

    private fun cancelHardwareRequest() {
        cancellationSignal?.cancel()
        cancellationSignal = null
        legacyListener?.let { listener ->
            runCatching { locationManager?.removeUpdates(listener) }
        }
        legacyListener = null
    }

    private fun clearTimersAndHandles() {
        timeoutRunnable?.let(mainHandler::removeCallbacks)
        timeoutRunnable = null
        cancellationSignal = null
        legacyListener = null
    }

    companion object {
        const val DEFAULT_TIMEOUT_MILLIS = 15_000L
        val LOCATION_PERMISSIONS = arrayOf(
            Manifest.permission.ACCESS_COARSE_LOCATION,
            Manifest.permission.ACCESS_FINE_LOCATION,
        )
    }
}
