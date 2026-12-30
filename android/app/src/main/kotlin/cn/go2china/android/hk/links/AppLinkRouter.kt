package cn.go2china.android.hk.links

import cn.go2china.android.hk.trips.PublicShowCardSanitizer
import java.net.URI
import java.net.URISyntaxException
import java.net.URLDecoder

/**
 * Android App Links (`https://go2china.space`) strict URI parser & router (B110-6).
 *
 * Security invariants:
 * - Strictly accepts ONLY `https://go2china.space` and `https://www.go2china.space` on default port (443).
 * - Rejects `http://`, foreign hosts, non-443 ports, userinfo, path traversal (`..`), control characters,
 *   oversized slugs, unallowlisted query parameters per route, excessive URL encoding, and any decoded PII.
 * - Matches `<intent-filter android:autoVerify="true">` in `hk` and `release` manifests.
 */
sealed interface AppLinkDestination {
    data class SharedTrip(val shareSlug: String) : AppLinkDestination
    data class PlanHandoff(val cityKey: String?) : AppLinkDestination
    data class WalletHandoff(val section: String, val orderRef: String?) : AppLinkDestination
    data object ChinaReadyStart : AppLinkDestination
    data object ChinaSim : AppLinkDestination
    data class OfficialTicketGuide(val venueSlug: String) : AppLinkDestination
    data class ToolHandoff(val toolSlug: String) : AppLinkDestination
}

object AppLinkRouter {
    val ALLOWED_HOSTS: Set<String> = setOf("go2china.space", "www.go2china.space")
    private const val MAX_DECODE_ROUNDS = 4
    private val PERCENT_RE = Regex("%[0-9a-fA-F]{2}")
    private val SLUG_RE = Regex("^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")
    private val CITY_KEY_RE = Regex("^CN_[0-9]{6}$")
    private val ALLOWED_WALLET_SECTIONS = setOf("esim", "orders", "cards", "home")
    private val FORBIDDEN_QUERY_KEYS = setOf("email", "phone", "passport", "token", "password", "secret", "bearer", "session")
    private val ROUTE_QUERY_ALLOWLIST: Map<String, Set<String>> = mapOf(
        "t" to emptySet(),
        "plan" to setOf("city"),
        "wallet" to emptySet(),
        "start" to emptySet(),
        "sim" to emptySet(),
        "tickets" to emptySet(),
        "tools" to emptySet(),
    )

    fun parse(rawUri: String?): AppLinkDestination? {
        if (rawUri.isNullOrBlank() || rawUri.length > 512) return null
        if (rawUri.any { it.code !in 0x21..0x7E }) return null
        val uri = try {
            URI(rawUri)
        } catch (_: URISyntaxException) {
            return null
        }
        if (!uri.scheme.equals("https", ignoreCase = true)) return null
        if (uri.rawUserInfo != null || uri.userInfo != null) return null
        if (uri.rawFragment != null) return null
        if (uri.port !in setOf(-1, 443)) return null
        val host = uri.host?.lowercase() ?: return null
        if (host !in ALLOWED_HOSTS) return null
        val rawPath = uri.rawPath ?: return null
        if (".." in rawPath || "//" in rawPath || '\\' in rawPath) return null

        val decodedPath = decodeBounded(rawPath) ?: return null
        if (".." in decodedPath || '\\' in decodedPath || PublicShowCardSanitizer.containsPrivateLeak(decodedPath)) {
            return null
        }

        val segments = rawPath.split('/').filter { it.isNotEmpty() }
        if (segments.isEmpty()) return null
        val routeKey = segments[0]
        val allowedQueryKeys = ROUTE_QUERY_ALLOWLIST[routeKey] ?: return null
        val query = parseSafeQuery(uri.rawQuery, allowedQueryKeys) ?: return null

        return when (routeKey) {
            "t" -> {
                if (segments.size != 2) return null
                val slug = segments[1]
                if (!SLUG_RE.matches(slug)) return null
                AppLinkDestination.SharedTrip(slug)
            }
            "plan" -> {
                if (segments.size > 1) return null
                val city = query["city"]?.takeIf { CITY_KEY_RE.matches(it) }
                if (query["city"] != null && city == null) return null
                AppLinkDestination.PlanHandoff(city)
            }
            "wallet" -> {
                val section = segments.getOrNull(1)?.lowercase() ?: "home"
                if (section !in ALLOWED_WALLET_SECTIONS || segments.size > 3) return null
                val orderRef = segments.getOrNull(2)
                if (orderRef != null && !SLUG_RE.matches(orderRef)) return null
                AppLinkDestination.WalletHandoff(section, orderRef)
            }
            "start" -> {
                if (segments.size != 1) return null
                AppLinkDestination.ChinaReadyStart
            }
            "sim" -> {
                if (segments.size != 1) return null
                AppLinkDestination.ChinaSim
            }
            "tickets" -> {
                if (segments.size != 2) return null
                val slug = segments[1]
                if (!SLUG_RE.matches(slug)) return null
                AppLinkDestination.OfficialTicketGuide(slug)
            }
            "tools" -> {
                if (segments.size != 2) return null
                val slug = segments[1]
                if (!SLUG_RE.matches(slug)) return null
                AppLinkDestination.ToolHandoff(slug)
            }
            else -> null
        }
    }

    private fun decodeBounded(raw: String): String? {
        var current = raw
        for (i in 0 until MAX_DECODE_ROUNDS) {
            val decoded = try {
                URLDecoder.decode(current, "UTF-8")
            } catch (_: IllegalArgumentException) {
                return null
            }
            if (decoded == current) return current
            current = decoded
        }
        return if (PERCENT_RE.containsMatchIn(current)) null else current
    }

    private fun parseSafeQuery(rawQuery: String?, allowedKeys: Set<String>): Map<String, String>? {
        if (rawQuery.isNullOrEmpty()) return emptyMap()
        val result = linkedMapOf<String, String>()
        for (pair in rawQuery.split('&')) {
            if (pair.isEmpty()) continue
            val eq = pair.indexOf('=')
            val rawKey = if (eq >= 0) pair.substring(0, eq) else pair
            val rawValue = if (eq >= 0) pair.substring(eq + 1) else ""
            val key = (decodeBounded(rawKey) ?: return null).lowercase()
            if (key in FORBIDDEN_QUERY_KEYS || key !in allowedKeys) return null
            if (key in result) return null
            val decodedValue = decodeBounded(rawValue) ?: return null
            if (decodedValue.length > 128 || PublicShowCardSanitizer.containsPrivateLeak(decodedValue)) return null
            result[key] = decodedValue
        }
        return result
    }
}
