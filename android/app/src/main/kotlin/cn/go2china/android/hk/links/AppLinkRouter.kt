package cn.go2china.android.hk.links

import java.net.URI
import java.net.URISyntaxException

/**
 * Android App Links (`https://go2china.space`) strict URI parser & router (B110-6).
 *
 * Security invariants:
 * - Strictly accepts ONLY `https://go2china.space` and `https://www.go2china.space`.
 * - Rejects `http://`, foreign hosts, userinfo, path traversal (`..`), control characters,
 *   oversized slugs, and any PII query fields (`email`, `passport`, `phone`, `token`, `password`).
 * - Matches `<intent-filter android:autoVerify="true">` in `hk` and `release` manifests.
 */
sealed interface AppLinkDestination {
    data class SharedTrip(val shareSlug: String) : AppLinkDestination
    data class PlanHandoff(val cityKey: String?) : AppLinkDestination
    data class WalletHandoff(val section: String, val orderRef: String?) : AppLinkDestination
    data object ChinaReadyStart : AppLinkDestination
    data class OfficialTicketGuide(val venueSlug: String) : AppLinkDestination
    data class ToolHandoff(val toolSlug: String) : AppLinkDestination
}

object AppLinkRouter {
    val ALLOWED_HOSTS: Set<String> = setOf("go2china.space", "www.go2china.space")
    private val SLUG_RE = Regex("^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")
    private val CITY_KEY_RE = Regex("^CN_[0-9]{6}$")
    private val ALLOWED_WALLET_SECTIONS = setOf("esim", "orders", "cards", "home")
    private val FORBIDDEN_QUERY_KEYS = setOf("email", "phone", "passport", "token", "password", "secret", "bearer", "session")

    fun parse(rawUri: String?): AppLinkDestination? {
        if (rawUri.isNullOrBlank() || rawUri.length > 512) return null
        if (rawUri.any { it.isISOControl() || it.isWhitespace() }) return null
        val uri = try {
            URI(rawUri)
        } catch (_: URISyntaxException) {
            return null
        }
        if (!uri.scheme.equals("https", ignoreCase = true)) return null
        if (uri.rawUserInfo != null || uri.userInfo != null) return null
        val host = uri.host?.lowercase() ?: return null
        if (host !in ALLOWED_HOSTS) return null
        val rawPath = uri.rawPath ?: return null
        if (".." in rawPath || "//" in rawPath || '\\' in rawPath) return null

        val query = parseSafeQuery(uri.rawQuery) ?: return null
        val segments = rawPath.split('/').filter { it.isNotEmpty() }
        if (segments.isEmpty()) return null

        return when (segments[0]) {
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

    private fun parseSafeQuery(rawQuery: String?): Map<String, String>? {
        if (rawQuery.isNullOrEmpty()) return emptyMap()
        val result = linkedMapOf<String, String>()
        for (pair in rawQuery.split('&')) {
            if (pair.isEmpty()) continue
            val eq = pair.indexOf('=')
            val key = (if (eq >= 0) pair.substring(0, eq) else pair).lowercase()
            if (key in FORBIDDEN_QUERY_KEYS) return null
            val value = if (eq >= 0) pair.substring(eq + 1) else ""
            if (value.length > 128) return null
            result[key] = value
        }
        return result
    }
}
