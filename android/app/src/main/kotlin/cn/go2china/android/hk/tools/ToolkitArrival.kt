package cn.go2china.android.hk.tools

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.trips.sha
import com.google.gson.JsonObject
import com.google.gson.Strictness
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonToken
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeParseException

internal enum class ArrivalTrustSource {
    VERIFIED_TRAVEL_EVENT,
    PROBE_FIXTURE,
}

internal sealed interface ArrivalValidity {
    data class Active(val validUntil: Instant) : ArrivalValidity
    data class Expired(val reason: String) : ArrivalValidity
    data object InactiveSession : ArrivalValidity
}

internal sealed interface ArrivalEventParseResult {
    data class Trusted(val arrival: ToolkitArrival, val validUntil: Instant) : ArrivalEventParseResult
    data class Unconfirmed(val reason: String) : ArrivalEventParseResult
    data class Expired(val reason: String) : ArrivalEventParseResult
    data class Rejected(val reason: String) : ArrivalEventParseResult
}

/**
 * Strict contract parser for trusted arrival events injected by the shell.
 * Rejects planned itinerary dates, manual flight inputs, boarding times, device GPS and unconfirmed records.
 */
internal object ArrivalEventContract {
    const val VERSION = "ARRIVAL-EVENT.1"
    const val SOURCE_VERIFIED = "verified_border_or_flight_arrival"
    const val SOURCE_PROBE = "probe_arrival_fixture"
    private const val MAX_BYTES = 2048

    private val unconfirmedSources = setOf(
        "planned_itinerary",
        "manual_flight",
        "boarding_time",
        "device_gps",
        "unconfirmed",
        "predicted",
    )

    private val requiredKeys = setOf(
        "version", "trip_id", "arrival_day", "source_kind",
        "confirmed", "observed_at", "expires_at", "probe_only", "evidence_ref",
    )

    private fun parseStrictJson(raw: String): JsonObject? = try {
        if (raw.encodeToByteArray().size > MAX_BYTES) null
        else JsonReader(raw.reader()).use { reader ->
            reader.strictness = Strictness.STRICT
            if (reader.peek() != JsonToken.BEGIN_OBJECT) return@use null
            val obj = JsonObject()
            reader.beginObject()
            while (reader.hasNext()) {
                val key = reader.nextName()
                if (obj.has(key)) return@use null
                when (reader.peek()) {
                    JsonToken.STRING -> obj.addProperty(key, reader.nextString())
                    JsonToken.BOOLEAN -> obj.addProperty(key, reader.nextBoolean())
                    else -> return@use null
                }
            }
            reader.endObject()
            if (reader.peek() != JsonToken.END_DOCUMENT) null else obj
        }
    } catch (_: Exception) {
        null
    }

    private fun parseInstant(text: String): Instant = try {
        OffsetDateTime.parse(text).toInstant()
    } catch (_: DateTimeParseException) {
        Instant.parse(text)
    }

    fun parse(
        rawJson: String,
        client: HkClient,
        isProbe: Boolean,
        now: Instant,
        zone: ZoneId,
    ): ArrivalEventParseResult {
        if (client.scope.isBlank() || !client.isCurrent()) {
            return ArrivalEventParseResult.Rejected("session_mismatch")
        }
        val obj = parseStrictJson(rawJson) ?: return ArrivalEventParseResult.Rejected("malformed_payload")
        if (obj.keySet() != requiredKeys) return ArrivalEventParseResult.Rejected("unexpected_fields")

        fun str(key: String) = obj.get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        fun bool(key: String) = obj.get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean

        if (str("version") != VERSION) return ArrivalEventParseResult.Rejected("wrong_version")
        val tripId = str("trip_id")?.trim().orEmpty()
        if (tripId.isEmpty() || tripId.length > 128 || tripId.any(Char::isISOControl)) {
            return ArrivalEventParseResult.Rejected("blank_trip_id")
        }
        val probeOnly = bool("probe_only") ?: return ArrivalEventParseResult.Rejected("malformed_payload")
        if (probeOnly != isProbe) return ArrivalEventParseResult.Rejected("channel_mismatch")

        val sourceKind = str("source_kind") ?: return ArrivalEventParseResult.Rejected("malformed_payload")
        val confirmed = bool("confirmed") ?: return ArrivalEventParseResult.Rejected("malformed_payload")
        val evidenceRef = str("evidence_ref")?.trim().orEmpty()
        if (evidenceRef.isEmpty() || evidenceRef.length > 128 || evidenceRef.any(Char::isISOControl)) {
            return ArrivalEventParseResult.Unconfirmed("missing_evidence")
        }

        val trustSource = when {
            !confirmed -> return ArrivalEventParseResult.Unconfirmed("not_confirmed")
            sourceKind in unconfirmedSources -> return ArrivalEventParseResult.Unconfirmed(sourceKind)
            sourceKind == SOURCE_VERIFIED && !isProbe -> ArrivalTrustSource.VERIFIED_TRAVEL_EVENT
            sourceKind == SOURCE_PROBE && isProbe -> ArrivalTrustSource.PROBE_FIXTURE
            sourceKind == SOURCE_PROBE && !isProbe -> return ArrivalEventParseResult.Rejected("channel_mismatch")
            else -> return ArrivalEventParseResult.Unconfirmed("unverified_source")
        }

        val arrivalDay: LocalDate
        val observedAt: Instant
        val expiresAt: Instant
        try {
            arrivalDay = LocalDate.parse(str("arrival_day") ?: return ArrivalEventParseResult.Rejected("malformed_payload"))
            observedAt = parseInstant(str("observed_at") ?: return ArrivalEventParseResult.Rejected("malformed_payload"))
            expiresAt = parseInstant(str("expires_at") ?: return ArrivalEventParseResult.Rejected("malformed_payload"))
        } catch (_: DateTimeParseException) {
            return ArrivalEventParseResult.Rejected("invalid_time_window")
        }

        if (observedAt >= expiresAt) return ArrivalEventParseResult.Rejected("invalid_time_window")

        val startOfDay = arrivalDay.atStartOfDay(zone).toInstant()
        val endOfDay = arrivalDay.plusDays(1).atStartOfDay(zone).toInstant()
        val localToday = now.atZone(zone).toLocalDate()

        if (now < observedAt) return ArrivalEventParseResult.Expired("before_observed_at")
        if (now >= expiresAt) return ArrivalEventParseResult.Expired("past_expires_at")
        if (localToday < arrivalDay) return ArrivalEventParseResult.Expired("before_arrival_day")
        if (localToday > arrivalDay || now >= endOfDay) return ArrivalEventParseResult.Expired("past_local_midnight")
        if (observedAt < startOfDay || observedAt.atZone(zone).toLocalDate() != arrivalDay) {
            return ArrivalEventParseResult.Expired("timezone_day_mismatch")
        }

        val arrival = ToolkitArrival(client, tripId, arrivalDay, observedAt, expiresAt, probeOnly, trustSource)
        val validity = arrival.statusAt(client, isProbe, now, zone)
        return when (validity) {
            is ArrivalValidity.Active -> ArrivalEventParseResult.Trusted(arrival, validity.validUntil)
            is ArrivalValidity.Expired -> ArrivalEventParseResult.Expired(validity.reason)
            ArrivalValidity.InactiveSession -> ArrivalEventParseResult.Rejected("session_mismatch")
        }
    }
}

/**
 * Supplied only by the shell from a verified, current arrival. This is not an itinerary parser:
 * an arbitrary trip start, boarding time, manual flight number or device position is not an arrival.
 * The shell must clear the projection before changing trips or revalidating the source.
 */
internal class ToolkitArrival(
    private val client: HkClient,
    private val tripId: String,
    private val arrivalDay: LocalDate,
    private val verifiedAt: Instant,
    private val expiresAt: Instant,
    private val probeOnly: Boolean,
    val trustSource: ArrivalTrustSource = if (probeOnly) ArrivalTrustSource.PROBE_FIXTURE else ArrivalTrustSource.VERIFIED_TRAVEL_EVENT,
) {
    // Store only opaque account and trip/day keys. The projection and timestamps are never persisted.
    val accountKey by lazy { "$probeOnly/${client.scope}".encodeToByteArray().sha() }
    val dayKey by lazy { "$accountKey/$arrivalDay/$tripId".encodeToByteArray().sha() }

    fun statusAt(owner: HkClient, isProbe: Boolean, now: Instant, zone: ZoneId): ArrivalValidity {
        if (owner !== client || probeOnly != isProbe || tripId.isBlank() || client.scope.isBlank() ||
            !client.isCurrent()) return ArrivalValidity.InactiveSession
        if (isProbe && trustSource != ArrivalTrustSource.PROBE_FIXTURE) return ArrivalValidity.InactiveSession
        if (!isProbe && trustSource != ArrivalTrustSource.VERIFIED_TRAVEL_EVENT) return ArrivalValidity.InactiveSession
        if (now < verifiedAt) return ArrivalValidity.Expired("before_observed_at")
        if (now >= expiresAt) return ArrivalValidity.Expired("past_expires_at")
        val startOfDay = arrivalDay.atStartOfDay(zone).toInstant()
        val endOfDay = arrivalDay.plusDays(1).atStartOfDay(zone).toInstant()
        // The 105 phase uses the device's Gregorian calendar day. A pre-trip observation
        // must not become an arrival by itself just because the clock crossed midnight.
        if (verifiedAt < startOfDay) return ArrivalValidity.Expired("observed_before_local_arrival_day")
        if (now.atZone(zone).toLocalDate() != arrivalDay || now >= endOfDay) {
            return ArrivalValidity.Expired("past_local_midnight")
        }
        return ArrivalValidity.Active(minOf(expiresAt, endOfDay))
    }

    fun validUntil(owner: HkClient, isProbe: Boolean, now: Instant, zone: ZoneId): Instant? =
        (statusAt(owner, isProbe, now, zone) as? ArrivalValidity.Active)?.validUntil
}

internal enum class ArrivalStep(val mask: Int, val zh: String, val en: String) {
    Entry(1, "入境前准备", "Before you land"),
    Pay(2, "开通手机支付", "Set up mobile payment"),
    Internet(4, "解决上网", "Get online"),
    Transfer(8, "出机场", "Leaving the airport"),
    Taxi(16, "打车去酒店", "Ride to your hotel"),
    Emergency(32, "应急求助", "Emergency help"),
}

internal class ArrivalMarks private constructor(private val bits: Int) {
    val count get() = Integer.bitCount(bits and 63)
    val dismissed get() = bits and 64 != 0
    fun checked(step: ArrivalStep) = bits and step.mask != 0
    fun toggle(step: ArrivalStep) = ArrivalMarks(bits xor step.mask)
    fun dismiss() = ArrivalMarks(bits or 64)

    // Newest first, with the same thirty-trip bound as the 105 dismissal list.
    fun stored(key: String, previous: String): String =
        (listOf("$key:$bits") + previous.lineSequence().filter { it.isNotEmpty() && !it.startsWith("$key:") }
            .take(29)).joinToString("\n")

    companion object {
        fun load(key: String, stored: String): ArrivalMarks {
            val record = stored.lineSequence().take(30).singleOrNull { it.startsWith("$key:") }
            val bits = record?.substringAfter(':')?.toIntOrNull()?.takeIf { it in 0..127 }
            return ArrivalMarks(bits ?: 0)
        }
    }
}
