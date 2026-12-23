package cn.go2china.android.hk.trips

import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.time.Instant

/** In-app choices only. No notification permission, scheduling or consent to share preferences. */
internal val tripKinds = linkedSetOf(Kind.closed_day, Kind.booking_release)

internal data class AlertChoices(
    val muted: Set<Kind> = emptySet(),
    val dismissed: Map<String, Instant> = emptyMap(),
) {
    val enabled get() = tripKinds - muted

    fun includes(record: Reminder, now: Instant) = record.kind in enabled && record.expires > now &&
        dismissed[record.dismissKey]?.isAfter(now) != true

    fun bytes(): ByteArray {
        val kinds = JsonObject()
        for (kind in tripKinds) kinds.addProperty(kind.name, kind in muted)
        val hidden = JsonObject()
        dismissed.forEach { (key, expires) -> hidden.addProperty(key, expires.toString()) }
        return data("muted" to kinds, "dismissed" to hidden).bytes()
    }

    companion object {
        fun decode(bytes: ByteArray): AlertChoices {
            val data = response(bytes)
            val kinds = data.field("muted").obj()
            val hidden = data.field("dismissed").obj()
            return AlertChoices(tripKinds.filter { kinds.flag(it.name) }.toSet(),
                hidden.keySet().associateWith { Instant.parse(hidden.text(it)) })
        }
    }
}

internal class ReminderTarget(val day: GuideDay, val stop: GuideStop)

/** A card is actionable only in the batch that was displayed, for the same live Journey. */
internal class TripAlerts(private val journey: Journey, private val vault: Roadbook) {
    private var source: TripGuide? = null
    private var cards: List<Reminder> = emptyList()

    fun load(guide: TripGuide, language: String): List<Reminder> {
        require(journey.guide === guide)
        source = null
        cards = emptyList()
        val enabled = vault.alertChoices().enabled
        val result = guide.owner.tripReminders(guide, language, enabled)
        val latest = vault.alertChoices()
        guide.owner.active()
        require(journey.guide === guide)
        source = guide
        cards = result.filter { latest.includes(it, guide.owner.clock()) }
        return cards
    }

    fun target(record: Reminder): ReminderTarget {
        val guide = requireNotNull(source)
        guide.owner.active()
        require(journey.guide === guide && record in cards)
        require(vault.alertChoices().includes(record, guide.owner.clock()))
        return requireNotNull(guide.reminderTarget(record))
    }

    fun setMuted(kind: Kind, muted: Boolean, record: Reminder? = null): AlertChoices {
        if (record != null) target(record)
        val updated = vault.setMuted(kind, muted, record)
        // Restoring a category never revives an old decision; a new read must supply it.
        cards = if (muted) cards.filterNot { it.kind == kind } else emptyList()
        return updated
    }

    fun dismiss(record: Reminder): AlertChoices {
        require(record.canDismiss)
        target(record)
        return vault.dismiss(record).also { cards = cards - record }
    }
}
