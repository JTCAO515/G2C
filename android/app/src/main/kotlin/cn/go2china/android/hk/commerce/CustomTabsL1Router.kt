package cn.go2china.android.hk.commerce

import cn.go2china.android.hk.lio.v4.AnswerBlockV2Identity
import java.net.URI
import java.net.URISyntaxException
import java.net.URLEncoder
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * Chrome Custom Tabs L1 External Commerce Attribution Router (ADR-0018 §2.5, §3, §4.1 / B110-6).
 *
 * Fail-closed security & commercial neutrality invariants:
 * - Default `affiliateEnabled = false`: NEVER appends affiliate tracking IDs when disabled or partner ID unset.
 * - Strict HTTPS + explicit host allowlist per partner (blocks `http:`, `javascript:`, userinfo, IP literals, open redirects).
 * - ADR-0018 R11: All 10 official-exclusive attractions ALWAYS return their official booking URL with
 *   `officialOnly = true` and `affiliateActive = false` (zero ticket commission!).
 * - Anonymous HMAC-SHA256 `sub_id` containing ZERO PII.
 */
data class L1PartnerSpec(
    val partnerId: String,
    val displayName: String,
    val idParam: String,
    val subIdParam: String,
    val allowedHosts: Set<String>,
    val defaultUrl: String,
)

data class OfficialVenueUrlRule(
    val venueId: String,
    val nameEn: String,
    val nameZh: String,
    val officialUrl: String,
    val keywords: List<String>,
)

data class L1AttributionConfig(
    val affiliateEnabled: Boolean = false,
    val partnerIds: Map<String, String> = emptyMap(),
    val subIdSecret: String? = null,
) {
    companion object {
        val FAIL_CLOSED_DEFAULT = L1AttributionConfig(affiliateEnabled = false)
    }
}

sealed interface L1LinkResolution {
    data class OpenCustomTab(
        val url: String,
        val host: String,
        val partnerId: String?,
        val officialOnly: Boolean,
        val affiliateActive: Boolean,
        val disclosureRequired: Boolean,
    ) : L1LinkResolution

    data class Blocked(val reason: String) : L1LinkResolution
}

object CustomTabsL1Router {
    val PARTNER_SPECS: Map<String, L1PartnerSpec> = mapOf(
        "travelpayouts" to L1PartnerSpec("travelpayouts", "Travelpayouts", "marker", "sub_id", setOf("tp.media", "c121.travelpayouts.com", "travelpayouts.com", "www.travelpayouts.com"), "https://www.travelpayouts.com/"),
        "tripcom_flight" to L1PartnerSpec("tripcom_flight", "Trip.com Flights", "Allianceid", "SID", setOf("www.trip.com", "trip.com", "us.trip.com", "uk.trip.com"), "https://www.trip.com/flights/"),
        "tripcom_hotel" to L1PartnerSpec("tripcom_hotel", "Trip.com Hotels", "Allianceid", "SID", setOf("www.trip.com", "trip.com", "us.trip.com", "uk.trip.com"), "https://www.trip.com/hotels/"),
        "tripcom_train" to L1PartnerSpec("tripcom_train", "Trip.com Trains", "Allianceid", "SID", setOf("www.trip.com", "trip.com", "us.trip.com", "uk.trip.com"), "https://www.trip.com/trains/"),
        "tripcom_ticket" to L1PartnerSpec("tripcom_ticket", "Trip.com Tickets", "Allianceid", "SID", setOf("www.trip.com", "trip.com", "us.trip.com", "uk.trip.com"), "https://www.trip.com/things-to-do/"),
        "klook" to L1PartnerSpec("klook", "Klook", "aid", "sub_id", setOf("www.klook.com", "klook.com"), "https://www.klook.com/"),
        "viator" to L1PartnerSpec("viator", "Viator", "pid", "mcid", setOf("www.viator.com", "viator.com"), "https://www.viator.com/"),
        "12go" to L1PartnerSpec("12go", "12Go", "z", "sub_id", setOf("12go.asia", "www.12go.asia", "12go.com", "www.12go.com"), "https://12go.asia/en"),
        "wise" to L1PartnerSpec("wise", "Wise", "utm_source", "utm_content", setOf("wise.com", "www.wise.com"), "https://wise.com/"),
        "bounce" to L1PartnerSpec("bounce", "Bounce", "ref", "sub_id", setOf("usebounce.com", "www.usebounce.com", "bounce.com", "www.bounce.com"), "https://bounce.com/"),
    )

    /** All 10 official-exclusive attractions aligned 1:1 with `OFFICIAL_ONLY_RULES` and `AnswerBlockV2Identity`. */
    val OFFICIAL_EXCLUSIVE_VENUES: List<OfficialVenueUrlRule> = listOf(
        OfficialVenueUrlRule("beijing.palace-museum", "The Palace Museum", "故宫博物院", "https://ticket.dpm.org.cn/", listOf("故宫", "故宫博物院", "紫禁城", "palace museum", "forbidden city")),
        OfficialVenueUrlRule("beijing.national-museum", "National Museum of China", "中国国家博物馆", "https://www.chnmuseum.cn/", listOf("国家博物馆", "中国国家博物馆", "国博", "national museum")),
        OfficialVenueUrlRule("beijing.mao-mausoleum", "Chairman Mao Memorial Hall", "毛主席纪念堂", "https://cpc.people.com.cn/GB/143527/143528/index.html", listOf("毛主席纪念堂", "mao mausoleum", "chairman mao memorial")),
        OfficialVenueUrlRule("beijing.tiananmen-rostrum", "Tian'anmen Rostrum", "天安门城楼", "https://www.tiananmenchenglou.com/", listOf("天安门城楼", "tiananmen rostrum", "tian'anmen rostrum")),
        OfficialVenueUrlRule("beijing.tiananmen-square", "Tian'anmen Square", "天安门广场", "https://english.beijing.gov.cn/latest/news/202409/t20240923_3903395.html", listOf("天安门广场", "天安门", "tiananmen square", "tian'anmen square")),
        OfficialVenueUrlRule("xian.shaanxi-history-museum", "Shaanxi History Museum", "陕西历史博物馆", "https://www.sxhm.com/guide.html", listOf("陕西历史博物馆", "陕历博", "shaanxi history museum")),
        OfficialVenueUrlRule("beijing.prince-gong-mansion", "Prince Kung's Palace Museum", "恭王府博物馆", "https://www.pgm.org.cn/", listOf("恭王府", "恭王府博物馆", "prince kung", "prince gong")),
        OfficialVenueUrlRule("xian.beilin-museum", "Xi'an Beilin Museum", "西安碑林博物馆", "https://www.beilin-museum.com/", listOf("西安碑林", "碑林博物馆", "beilin museum", "forest of stone steles")),
        OfficialVenueUrlRule("chengdu.museum", "Chengdu Museum", "成都博物馆", "https://www.cdmuseum.com/", listOf("成都博物馆", "成博", "chengdu museum")),
        OfficialVenueUrlRule("shanghai.museum-east", "Shanghai Museum East", "上海博物馆东馆", "https://www.shanghaimuseum.net/", listOf("上海博物馆东馆", "上博东馆", "shanghai museum east")),
    )

    fun matchOfficialExclusive(
        venueId: String? = null,
        venueName: String? = null,
        targetRef: String? = null,
    ): OfficialVenueUrlRule? {
        if (venueId != null) {
            OFFICIAL_EXCLUSIVE_VENUES.firstOrNull { it.venueId == venueId }?.let { return it }
        }
        if (targetRef != null) {
            OFFICIAL_EXCLUSIVE_VENUES.firstOrNull {
                AnswerBlockV2Identity.officialVenueTargetRef(it.venueId) == targetRef
            }?.let { return it }
        }
        if (!venueName.isNullOrBlank()) {
            val lowered = venueName.trim().lowercase()
            OFFICIAL_EXCLUSIVE_VENUES.firstOrNull { rule ->
                rule.keywords.any { kw -> kw.lowercase() in lowered }
            }?.let { return it }
        }
        return null
    }

    /** Generates an anonymous, zero-PII HMAC-SHA256 `sub_id` (16 lowercase hex bytes = 32 chars). */
    fun anonymousSubId(opaqueSessionBucket: String, partnerId: String, secret: String): String {
        require(opaqueSessionBucket.isNotBlank() && secret.isNotBlank())
        require('@' !in opaqueSessionBucket && '+' !in opaqueSessionBucket) {
            "opaqueSessionBucket must never contain raw email or phone PII"
        }
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(secret.toByteArray(Charsets.UTF_8), "HmacSHA256"))
        val digest = mac.doFinal("g2c:l1:$partnerId:$opaqueSessionBucket".toByteArray(Charsets.UTF_8))
        return digest.take(16).joinToString("") { "%02x".format(it) }
    }

    fun resolve(
        partnerId: String,
        destinationUrl: String? = null,
        venueId: String? = null,
        venueName: String? = null,
        targetRef: String? = null,
        opaqueSessionBucket: String? = null,
        config: L1AttributionConfig = L1AttributionConfig.FAIL_CLOSED_DEFAULT,
    ): L1LinkResolution {
        // 1. ADR-0018 R11: 10 official-exclusive venues NEVER receive partner/affiliate links.
        val official = matchOfficialExclusive(venueId = venueId, venueName = venueName, targetRef = targetRef)
        if (official != null) {
            val officialUri = parseSafeHttpsUri(official.officialUrl)
                ?: return L1LinkResolution.Blocked("invalid_official_url")
            return L1LinkResolution.OpenCustomTab(
                url = official.officialUrl,
                host = officialUri.host.lowercase(),
                partnerId = null,
                officialOnly = true,
                affiliateActive = false,
                disclosureRequired = false,
            )
        }

        // 2. Partner lookup & strict HTTPS + allowlist host check.
        val spec = PARTNER_SPECS[partnerId] ?: return L1LinkResolution.Blocked("unknown_partner")
        val targetUrl = destinationUrl?.trim()?.takeIf { it.isNotEmpty() } ?: spec.defaultUrl
        val uri = parseSafeHttpsUri(targetUrl) ?: return L1LinkResolution.Blocked("unsafe_destination_url")
        val host = uri.host.lowercase()
        if (host !in spec.allowedHosts) {
            return L1LinkResolution.Blocked("host_not_allowlisted")
        }

        // 3. Fail-closed attribution: strip/omit affiliate IDs unless explicitly enabled AND partner ID is configured.
        val configuredId = config.partnerIds[partnerId]?.trim()?.takeIf { it.isNotEmpty() }
        if (!config.affiliateEnabled || configuredId == null) {
            return L1LinkResolution.OpenCustomTab(
                url = targetUrl,
                host = host,
                partnerId = spec.partnerId,
                officialOnly = false,
                affiliateActive = false,
                disclosureRequired = true,
            )
        }

        val queryParams = linkedMapOf<String, String>()
        if (!uri.rawQuery.isNullOrEmpty()) {
            uri.rawQuery.split('&').forEach { pair ->
                val eq = pair.indexOf('=')
                if (eq > 0) {
                    queryParams[pair.substring(0, eq)] = pair.substring(eq + 1)
                }
            }
        }
        queryParams[spec.idParam] = URLEncoder.encode(configuredId, "UTF-8").replace("+", "%20")
        val secret = config.subIdSecret?.trim()?.takeIf { it.isNotEmpty() }
        if (secret != null && !opaqueSessionBucket.isNullOrBlank()) {
            val subId = anonymousSubId(opaqueSessionBucket, spec.partnerId, secret)
            queryParams[spec.subIdParam] = subId
        }
        val rebuiltQuery = queryParams.entries.joinToString("&") { (k, v) -> "$k=$v" }
        val baseWithoutQuery = targetUrl.substringBefore('?').substringBefore('#')
        val attributedUrl = if (rebuiltQuery.isEmpty()) baseWithoutQuery else "$baseWithoutQuery?$rebuiltQuery"
        return L1LinkResolution.OpenCustomTab(
            url = attributedUrl,
            host = host,
            partnerId = spec.partnerId,
            officialOnly = false,
            affiliateActive = true,
            disclosureRequired = true,
        )
    }

    private fun parseSafeHttpsUri(raw: String): URI? {
        if (raw.length > 2048 || raw.any { it.isISOControl() || it.isWhitespace() }) return null
        val uri = try {
            URI(raw)
        } catch (_: URISyntaxException) {
            return null
        }
        if (!uri.scheme.equals("https", ignoreCase = true)) return null
        if (uri.rawUserInfo != null || uri.userInfo != null) return null
        val host = uri.host?.lowercase() ?: return null
        if (host.isEmpty() || host == "localhost" || host.endsWith(".local")) return null
        if (host.matches(Regex("^\\d+\\.\\d+\\.\\d+\\.\\d+$")) || ':' in host) return null
        return uri
    }
}
