package cn.go2china.android.hk.trips.map

import cn.go2china.android.hk.trips.param
import java.util.Locale

internal data class MapNavigationTarget(
    val stopId: String,
    val label: String,
    val latitude: Double,
    val longitude: Double,
    val crs: String,
    val geoUri: String,
)

internal sealed interface MapNavigationResult {
    data object Launched : MapNavigationResult
    data object ConfirmationRequired : MapNavigationResult
    data object BlockedInProbe : MapNavigationResult
    data object BlockedUnverifiedTarget : MapNavigationResult
    data object BlockedPackageOrSession : MapNavigationResult
    data object HandlerUnavailable : MapNavigationResult
}

/**
 * Safe external `geo:` navigation handoff for Trips → Map (105.1e).
 *
 * Security & honesty invariants:
 * - Only stops with a validated GCJ-02 coordinate can build a target (never fabricates coordinates).
 * - Never includes private street addresses, room numbers, notes, or stop IDs in the outgoing URI.
 * - Never dispatches without explicit user confirmation (`confirmed = true`).
 * - Blocked unconditionally in `hkProbe` or outside package `cn.go2china.android.sandbox.hk` or when session ended.
 * - Leaves snapshot coordinate strings untouched; discloses GCJ-02 datum caveat in the confirmation dialog.
 */
internal object MapNavigationHandoff {
    const val HK_PACKAGE = "cn.go2china.android.sandbox.hk"
    private const val MAX_LABEL_LENGTH = 80

    fun buildTarget(stop: MapStop): MapNavigationTarget? {
        val coord = stop.point.coordinate ?: return null
        val pos = coord.position ?: return null
        if (coord.crs != "GCJ-02") return null
        if (!pos.lat.isFinite() || !pos.lon.isFinite()) return null
        if (pos.lat !in -90.0..90.0 || pos.lon !in -180.0..180.0) return null
        val latStr = String.format(Locale.US, "%.6f", pos.lat)
        val lonStr = String.format(Locale.US, "%.6f", pos.lon)
        val safeLabel = sanitizeLabel(stop.point.name)
        val uri = if (safeLabel.isEmpty()) {
            "geo:$latStr,$lonStr?q=$latStr,$lonStr"
        } else {
            val encodedLabel = safeLabel.param().replace("(", "%28").replace(")", "%29")
            "geo:$latStr,$lonStr?q=$latStr,$lonStr($encodedLabel)"
        }
        return MapNavigationTarget(
            stopId = stop.point.id,
            label = safeLabel,
            latitude = pos.lat,
            longitude = pos.lon,
            crs = coord.crs,
            geoUri = uri,
        )
    }

    fun dispatch(
        target: MapNavigationTarget?,
        confirmed: Boolean,
        packageName: String,
        isProbe: Boolean,
        isSessionCurrent: Boolean,
        launch: (String) -> Boolean,
    ): MapNavigationResult {
        if (!confirmed) return MapNavigationResult.ConfirmationRequired
        if (target == null || target.crs != "GCJ-02" || !target.geoUri.startsWith("geo:")) {
            return MapNavigationResult.BlockedUnverifiedTarget
        }
        if (isProbe) return MapNavigationResult.BlockedInProbe
        if (!isSessionCurrent || packageName != HK_PACKAGE) {
            return MapNavigationResult.BlockedPackageOrSession
        }
        if (!isSafeGeoUri(target.geoUri)) return MapNavigationResult.BlockedUnverifiedTarget
        return if (launch(target.geoUri)) MapNavigationResult.Launched
        else MapNavigationResult.HandlerUnavailable
    }

    fun sanitizeLabel(raw: String): String {
        val cleaned = buildString(raw.length) {
            for (ch in raw) {
                if (ch.code >= 0x20 && ch.code != 0x7F) append(ch) else append(' ')
            }
        }.trim().replace(Regex("\\s+"), " ")
        return if (cleaned.length <= MAX_LABEL_LENGTH) cleaned else cleaned.take(MAX_LABEL_LENGTH).trimEnd()
    }

    fun isSafeGeoUri(uri: String): Boolean {
        if (!uri.startsWith("geo:")) return false
        if (uri.any { it.code < 0x20 || it.code == 0x7F || it == '#' }) return false
        val body = uri.removePrefix("geo:")
        val parts = body.split("?q=", limit = 2)
        if (parts.size != 2) return false
        val coords = parts[0].split(",")
        if (coords.size != 2) return false
        val lat = coords[0].toDoubleOrNull() ?: return false
        val lon = coords[1].toDoubleOrNull() ?: return false
        if (!lat.isFinite() || !lon.isFinite() || lat !in -90.0..90.0 || lon !in -180.0..180.0) return false
        val q = parts[1]
        if ('&' in q || '?' in q || ':' in q) return false
        return q == parts[0] || (q.startsWith("${parts[0]}(") && q.endsWith(")"))
    }
}
