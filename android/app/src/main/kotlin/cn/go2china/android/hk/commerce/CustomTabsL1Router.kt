package cn.go2china.android.hk.commerce

import cn.go2china.android.hk.lio.v4.AnswerBlockV2Identity
import cn.go2china.android.hk.trips.PublicShowCardSanitizer
import java.net.URI
import java.net.URISyntaxException
import java.net.URLDecoder
import java.net.URLEncoder
import java.text.Normalizer
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * Chrome Custom Tabs L1 External Commerce Attribution Router (ADR-0018 §2.5, §3, §4.1 / B110-6).
 *
 * Fail-closed security & commercial neutrality invariants (aligned with `backend/cj_api/commerce/affiliate/links.py`):
 * - Default `affiliateEnabled = false`: ALWAYS strips caller-supplied affiliate tracking parameters
 *   (case-insensitively) and NEVER appends affiliate IDs when disabled or partner ID unset.
 * - Strict HTTPS + default port (443) + explicit host allowlist per partner (blocks `http:`, `javascript:`,
 *   userinfo, non-443 ports, IP literals, excessive URL encoding, open redirects).
 * - ADR-0018 R11: All 10 official-exclusive attractions ALWAYS return their official booking URL with
 *   `officialOnly = true` and `affiliateActive = false` (zero ticket commission!), matched across
 *   `venueId`, `targetRef` (both `officialVenueTargetRef` and `placeRef`), `venueName`, and iteratively
 *   URL-decoded `destinationUrl` (hosts + full alias keywords with NFKC/curly-quote/separator folding).
 * - Anonymous HMAC-SHA256 `sub_id` containing ZERO PII, rejecting non-opaque or PII-bearing session buckets.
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
    val placeId: String,
    val nameEn: String,
    val nameZh: String,
    val officialUrl: String,
    val keywords: List<String>,
    val officialHosts: Set<String> = emptySet(),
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

class UnsafeDestinationException(message: String) : IllegalArgumentException(message)

object CustomTabsL1Router {
    private const val MAX_UNQUOTE_ROUNDS = 8
    private val PERCENT_ESCAPE_RE = Regex("%[0-9a-fA-F]{2}")
    private val SEPARATOR_FOLD_RE = Regex("[-_./+]+")
    private val OPAQUE_BUCKET_RE = Regex("^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")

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

    /** Lowercase affiliate tracking parameter names stripped unconditionally (case-insensitive) on fail-closed / rebuild. */
    private val KNOWN_AFFILIATE_PARAMS_LOWER: Set<String> = buildSet {
        PARTNER_SPECS.values.forEach {
            add(it.idParam.lowercase())
            add(it.subIdParam.lowercase())
        }
        add("app_key")
        add("alliance_id")
    }

    /** All 10 official-exclusive attractions aligned 1:1 with `backend/cj_api/commerce/affiliate/links.py` & `AnswerBlockV2Identity`. */
    val OFFICIAL_EXCLUSIVE_VENUES: List<OfficialVenueUrlRule> = listOf(
        OfficialVenueUrlRule(
            venueId = "beijing.palace-museum",
            placeId = "pl_bj_gugong",
            nameEn = "The Palace Museum",
            nameZh = "故宫博物院",
            officialUrl = "https://ticket.dpm.org.cn/",
            keywords = listOf("故宫", "故宫博物院", "紫禁城", "the palace museum", "palace museum", "forbidden city", "palacemuseum", "forbiddencity"),
            officialHosts = setOf("dpm.org.cn", "ticket.dpm.org.cn", "www.dpm.org.cn"),
        ),
        OfficialVenueUrlRule(
            venueId = "beijing.national-museum",
            placeId = "pl_bj_guojia_bowuguan",
            nameEn = "National Museum of China",
            nameZh = "中国国家博物馆",
            officialUrl = "https://www.chnmuseum.cn/",
            keywords = listOf("国家博物馆", "中国国家博物馆", "国博", "national museum of china", "national museum"),
            officialHosts = setOf("chnmuseum.cn", "www.chnmuseum.cn", "pcticket.chnmuseum.cn"),
        ),
        OfficialVenueUrlRule(
            venueId = "beijing.mao-mausoleum",
            placeId = "pl_bj_maozhuxi_jiniantang",
            nameEn = "Chairman Mao Memorial Hall",
            nameZh = "毛主席纪念堂",
            officialUrl = "https://cpc.people.com.cn/GB/143527/143528/index.html",
            keywords = listOf("毛主席纪念堂", "mao mausoleum", "chairman mao memorial", "chairman mao memorial hall", "chairman mao mausoleum", "mausoleum of mao zedong"),
            officialHosts = emptySet(),
        ),
        OfficialVenueUrlRule(
            venueId = "beijing.tiananmen-rostrum",
            placeId = "pl_bj_tiananmen",
            nameEn = "Tian'anmen Rostrum",
            nameZh = "天安门城楼",
            officialUrl = "https://www.tiananmenchenglou.com/",
            keywords = listOf("天安门城楼", "tiananmen rostrum", "tian'anmen rostrum", "tiananmen gate tower", "tian'anmen gate tower"),
            officialHosts = setOf("tiananmenchenglou.com", "www.tiananmenchenglou.com"),
        ),
        OfficialVenueUrlRule(
            venueId = "beijing.tiananmen-square",
            placeId = "pl_bj_tiananmen_guangchang",
            nameEn = "Tian'anmen Square",
            nameZh = "天安门广场",
            officialUrl = "https://english.beijing.gov.cn/latest/news/202409/t20240923_3903395.html",
            keywords = listOf("天安门广场", "天安门", "tiananmen square", "tian'anmen square", "tiananmen", "tian'anmen"),
            officialHosts = emptySet(),
        ),
        OfficialVenueUrlRule(
            venueId = "xian.shaanxi-history-museum",
            placeId = "pl_xa_shaanxi_lishi_bowuguan",
            nameEn = "Shaanxi History Museum",
            nameZh = "陕西历史博物馆",
            officialUrl = "https://www.sxhm.com/guide.html",
            keywords = listOf("陕西历史博物馆本馆", "陕西历史博物馆", "陕历博", "shaanxi history museum"),
            officialHosts = setOf("sxhm.com", "www.sxhm.com", "en.sxhm.com"),
        ),
        OfficialVenueUrlRule(
            venueId = "beijing.prince-gong-mansion",
            placeId = "pl_bj_gongwangfu",
            nameEn = "Prince Kung's Palace Museum",
            nameZh = "恭王府博物馆",
            officialUrl = "https://www.pgm.org.cn/",
            keywords = listOf("恭王府", "恭王府博物馆", "prince kung", "prince gong", "prince kung's palace museum", "prince kung's mansion", "prince gong's mansion", "prince gong mansion"),
            officialHosts = setOf("pgm.org.cn", "www.pgm.org.cn"),
        ),
        OfficialVenueUrlRule(
            venueId = "xian.beilin-museum",
            placeId = "pl_xa_beilin",
            nameEn = "Xi'an Beilin Museum",
            nameZh = "西安碑林博物馆",
            officialUrl = "https://www.beilin-museum.com/",
            keywords = listOf("西安碑林", "西安碑林博物馆", "碑林博物馆", "碑林", "xi'an beilin museum", "beilin museum", "forest of stone steles", "forest of steles"),
            officialHosts = setOf("beilin-museum.com", "www.beilin-museum.com"),
        ),
        OfficialVenueUrlRule(
            venueId = "chengdu.museum",
            placeId = "pl_cd_chengdu_bowuguan",
            nameEn = "Chengdu Museum",
            nameZh = "成都博物馆",
            officialUrl = "https://www.cdmuseum.com/",
            keywords = listOf("成都博物馆", "成博", "chengdu museum"),
            officialHosts = setOf("cdmuseum.com", "www.cdmuseum.com"),
        ),
        OfficialVenueUrlRule(
            venueId = "shanghai.museum-east",
            placeId = "pl_sh_shangbo_dongguan",
            nameEn = "Shanghai Museum East",
            nameZh = "上海博物馆东馆",
            officialUrl = "https://www.shanghaimuseum.net/",
            keywords = listOf("上海博物馆东馆", "上博东馆", "shanghai museum east"),
            officialHosts = setOf("shanghaimuseum.net", "www.shanghaimuseum.net"),
        ),
    )

    private fun normalizeMatchText(raw: String?): String {
        if (raw.isNullOrBlank()) return ""
        val nfkc = Normalizer.normalize(raw, Normalizer.Form.NFKC)
        val foldedQuotes = buildString(nfkc.length) {
            for (ch in nfkc) {
                when (ch) {
                    '\u2018', '\u2019', '\u02BC', '\uFF07', '`' -> append('\'')
                    else -> append(ch)
                }
            }
        }
        return foldedQuotes.lowercase().trim()
    }

    private fun foldSeparators(value: String): String =
        SEPARATOR_FOLD_RE.replace(value, " ").trim().replace(Regex("\\s+"), " ")

    private fun decodeToFixedPoint(raw: String): String {
        var current = raw
        for (i in 0 until MAX_UNQUOTE_ROUNDS) {
            val decoded = try {
                URLDecoder.decode(current, "UTF-8")
            } catch (_: IllegalArgumentException) {
                throw UnsafeDestinationException("malformed percent-encoding in destination URL")
            }
            if (decoded == current) return current
            current = decoded
        }
        if (PERCENT_ESCAPE_RE.containsMatchIn(current)) {
            throw UnsafeDestinationException("excessively encoded destination URL rejected")
        }
        return current
    }

    private fun hostMatchesText(text: String, host: String): Boolean {
        val pattern = Regex("(?<![a-z0-9-])${Regex.escape(host)}(?![a-z0-9-]|(?:\\.[a-z0-9]))")
        return pattern.containsMatchIn(text)
    }

    fun matchOfficialExclusive(
        venueId: String? = null,
        venueName: String? = null,
        targetRef: String? = null,
        destinationUrl: String? = null,
    ): OfficialVenueUrlRule? {
        val normVid = normalizeMatchText(venueId)
        val normVname = normalizeMatchText(venueName)
        val foldedVname = foldSeparators(normVname)

        var parsedHost = ""
        var decodedTarget = ""
        var foldedTarget = ""
        if (!destinationUrl.isNullOrBlank()) {
            val parsed = try {
                URI(destinationUrl.trim())
            } catch (_: URISyntaxException) {
                throw UnsafeDestinationException("malformed destination URL")
            }
            parsedHost = parsed.host?.lowercase().orEmpty()
            val rawParts = listOfNotNull(parsed.rawPath, parsed.rawQuery, parsed.rawFragment).joinToString(" ")
            decodedTarget = normalizeMatchText(decodeToFixedPoint(rawParts))
            foldedTarget = foldSeparators(decodedTarget)
        }

        for (rule in OFFICIAL_EXCLUSIVE_VENUES) {
            if (normVid.isNotEmpty() && normVid == rule.venueId) return rule
            if (!targetRef.isNullOrBlank()) {
                val cleanRef = targetRef.trim().lowercase()
                if (cleanRef == AnswerBlockV2Identity.officialVenueTargetRef(rule.venueId) ||
                    cleanRef == AnswerBlockV2Identity.placeRef(rule.placeId)
                ) {
                    return rule
                }
            }
            for (officialHost in rule.officialHosts) {
                if (parsedHost.isNotEmpty() && (parsedHost == officialHost || parsedHost.endsWith(".$officialHost"))) {
                    return rule
                }
                if (decodedTarget.isNotEmpty() && hostMatchesText(decodedTarget, officialHost)) {
                    return rule
                }
            }
            for (kw in rule.keywords) {
                val normKw = normalizeMatchText(kw)
                val foldedKw = foldSeparators(normKw)
                if (normVname.isNotEmpty() && (normKw in normVname || (foldedKw.isNotEmpty() && foldedKw in foldedVname))) {
                    return rule
                }
                if (decodedTarget.isNotEmpty() && (
                        normKw in decodedTarget ||
                            normKw.replace(' ', '-') in decodedTarget ||
                            (foldedKw.isNotEmpty() && foldedKw in foldedTarget)
                        )
                ) {
                    return rule
                }
            }
        }
        return null
    }

    fun isValidOpaqueSessionBucket(bucket: String): Boolean =
        OPAQUE_BUCKET_RE.matches(bucket) && !PublicShowCardSanitizer.containsPrivateLeak(bucket)

    /** Generates an anonymous, zero-PII HMAC-SHA256 `sub_id` (16 lowercase hex bytes = 32 chars). */
    fun anonymousSubId(opaqueSessionBucket: String, partnerId: String, secret: String): String {
        require(opaqueSessionBucket.isNotBlank() && secret.isNotBlank()) {
            "opaqueSessionBucket and secret must not be blank"
        }
        require(isValidOpaqueSessionBucket(opaqueSessionBucket)) {
            "opaqueSessionBucket must be an opaque ASCII token containing zero PII"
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
        val official = try {
            matchOfficialExclusive(
                venueId = venueId,
                venueName = venueName,
                targetRef = targetRef,
                destinationUrl = destinationUrl,
            )
        } catch (_: UnsafeDestinationException) {
            return L1LinkResolution.Blocked("unsafe_destination_url")
        }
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

        // 2. Partner lookup & strict HTTPS + default port (443) + allowlist host check.
        val spec = PARTNER_SPECS[partnerId] ?: return L1LinkResolution.Blocked("unknown_partner")
        val targetUrl = destinationUrl?.trim()?.takeIf { it.isNotEmpty() } ?: spec.defaultUrl
        val uri = parseSafeHttpsUri(targetUrl) ?: return L1LinkResolution.Blocked("unsafe_destination_url")
        val host = uri.host.lowercase()
        if (host !in spec.allowedHosts) {
            return L1LinkResolution.Blocked("host_not_allowlisted")
        }

        // 3. Unconditionally strip any incoming affiliate tracking params (case-insensitive) regardless of flag state.
        val strippedParams = mutableListOf<Pair<String, String>>()
        if (!uri.rawQuery.isNullOrEmpty()) {
            uri.rawQuery.split('&').forEach { pair ->
                if (pair.isEmpty()) return@forEach
                val eq = pair.indexOf('=')
                val key = if (eq >= 0) pair.substring(0, eq) else pair
                val value = if (eq >= 0) pair.substring(eq + 1) else ""
                if (key.lowercase() !in KNOWN_AFFILIATE_PARAMS_LOWER) {
                    strippedParams += key to value
                }
            }
        }
        val baseWithoutQuery = targetUrl.substringBefore('?').substringBefore('#')
        val cleanQuery = strippedParams.joinToString("&") { (k, v) -> if (v.isEmpty()) k else "$k=$v" }
        val plainUrl = if (cleanQuery.isEmpty()) baseWithoutQuery else "$baseWithoutQuery?$cleanQuery"

        // 4. Fail-closed attribution: emit plain stripped public URL unless explicitly enabled AND partner ID is configured.
        val configuredId = config.partnerIds[partnerId]?.trim()?.takeIf { it.isNotEmpty() }
        if (!config.affiliateEnabled || configuredId == null) {
            return L1LinkResolution.OpenCustomTab(
                url = plainUrl,
                host = host,
                partnerId = spec.partnerId,
                officialOnly = false,
                affiliateActive = false,
                disclosureRequired = true,
            )
        }

        val finalParams = strippedParams.toMutableList()
        finalParams += spec.idParam to URLEncoder.encode(configuredId, "UTF-8").replace("+", "%20")
        val secret = config.subIdSecret?.trim()?.takeIf { it.isNotEmpty() }
        if (secret != null && !opaqueSessionBucket.isNullOrBlank()) {
            if (!isValidOpaqueSessionBucket(opaqueSessionBucket)) {
                return L1LinkResolution.Blocked("invalid_session_bucket")
            }
            val subId = anonymousSubId(opaqueSessionBucket, spec.partnerId, secret)
            finalParams += spec.subIdParam to subId
        }
        val rebuiltQuery = finalParams.joinToString("&") { (k, v) -> if (v.isEmpty()) k else "$k=$v" }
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
        if (uri.port !in setOf(-1, 443)) return null
        val host = uri.host?.lowercase() ?: return null
        if (host.isEmpty() || host == "localhost" || host.endsWith(".local")) return null
        if (host.matches(Regex("^\\d+\\.\\d+\\.\\d+\\.\\d+$")) || ':' in host) return null
        return uri
    }
}
