package cn.go2china.android

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkResponse
import cn.go2china.android.hk.tools.picks.WishTarget
import cn.go2china.android.hk.trips.Trips
import cn.go2china.android.hk.trips.guideFrom
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.time.Instant
import java.time.LocalDate

/**
 * Project only the current plan of this Trips session for Picks. Never trigger a read here.
 * A write attempt invalidates the old target even if its response is lost. An older callback
 * cannot restore the old target after a newer read, a write, or an account change.
 */
internal class WishlistContext(
    private val delegate: HkClient,
    private val catalogId: (JsonObject) -> String? = { null },
) : HkClient by delegate {
    private var generation = 0L
    private var previous: Revision? = null
    private var verified by mutableStateOf<WishTarget?>(null)
    val target get() = if (delegate.isCurrent()) verified else null

    override fun execute(request: HkRequest): HkResponse {
        val read = request.path == "/v1/journey" && request.method == "GET"
        val write = request.method == "POST" && request.path.startsWith("/v1/journey/") &&
            request.path != "/v1/journey/proposals/confirmation"
        if (!read && !write) return delegate.execute(request)
        val ticket = synchronized(this) {
            verified = null
            ++generation
        }
        val result = delegate.execute(request)
        if (read && result.status == 200 && isCurrent()) {
            try {
                val json = response(result.body)
                val itinerary = json.current(Instant.now()).trip
                val next = itinerary?.let { project(json.field("trip").obj(), it) } ?: WishTarget(null)
                synchronized(this) {
                    val old = previous
                    val revision = itinerary?.revision
                    if (old != null && revision?.tripId == old.tripId &&
                        revision != old && revision.version <= old.version) return result
                    if (ticket == generation && isCurrent()) {
                        verified = next
                        previous = revision
                    }
                }
            } catch (_: IllegalArgumentException) {
                // Leave Picks unavailable. Trips receives the original response and reports the error.
                return result
            } catch (_: java.time.DateTimeException) {
                return result
            }
        }
        return result
    }

    private fun project(trip: JsonObject, itinerary: Itinerary): WishTarget {
        val content = trip.field("content").obj()
        val guide = Trips(delegate).guideFrom(trip, verified = itinerary.revision)
        val now = LocalDate.now()
        val start = guide.start
        val city = when {
            start == null -> guide.days.map { it.area }.distinct().singleOrNull()
            start > now -> guide.days.first().area
            else -> guide.today(now)?.area
        }
        val ids = content.field("items").asJsonArray.mapNotNull {
            val item = it.obj()
            val id = item.text("id")
            if (id.startsWith("place-pl_") || id.startsWith("pl_")) id else catalogId(item)
        }.toSet()
        return WishTarget(itinerary.revision.tripId, ids, itinerary.stops.size, city)
    }
}
