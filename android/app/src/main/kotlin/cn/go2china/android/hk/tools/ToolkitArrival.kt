package cn.go2china.android.hk.tools

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.trips.sha
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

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
) {
    // Store only opaque account and trip/day keys. The projection and timestamps are never persisted.
    val accountKey by lazy { "$probeOnly/${client.scope}".encodeToByteArray().sha() }
    val dayKey by lazy { "$accountKey/$arrivalDay/$tripId".encodeToByteArray().sha() }

    fun validUntil(owner: HkClient, isProbe: Boolean, now: Instant, zone: ZoneId): Instant? {
        if (owner !== client || probeOnly != isProbe || tripId.isBlank() || client.scope.isBlank() ||
            !client.isCurrent() || now < verifiedAt || now >= expiresAt) return null
        // The 105 phase uses the device's Gregorian calendar day. A pre-trip observation
        // must not become an arrival by itself just because the clock crossed midnight.
        if (now.atZone(zone).toLocalDate() != arrivalDay || verifiedAt < arrivalDay.atStartOfDay(zone).toInstant()) return null
        return minOf(expiresAt, arrivalDay.plusDays(1).atStartOfDay(zone).toInstant())
    }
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
