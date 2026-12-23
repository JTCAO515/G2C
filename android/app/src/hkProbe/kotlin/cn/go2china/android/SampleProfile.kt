package cn.go2china.android

import cn.go2china.android.hk.me.*
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import java.time.Instant
import java.time.YearMonth
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/** One L login only. No restricted PUT, authentication role, disk store or system clock change. */
internal class SampleProfile(override val owner: ProbeClient) : ProfilePractice {
    override val now = YearMonth.of(2026, 12)
    override val names = listOf("River", "Sky")
    override val months = listOf("1992-04", "2008-11", "2008-12", "2009-01", "2007-01")
    override val needs = setOf("vegetarian", "with_children", "other")
    override val otherOptions = listOf("Quiet room", "Window seat")
    private val format = DateTimeFormatter.ofPattern("uuuu-MM-dd'T'HH:mm:ss.SSS'+00:00'", java.util.Locale.ROOT)
        .withZone(ZoneOffset.UTC)
    @Volatile private var row = probeJson("""{"version":"ME-PROFILE.1","preferred_name":null,"birth_year_month":null,"help_with":[],"needs":[],"needs_other":null,"updated_at":null,"min_age":18}""")

    fun read() = if (owner.isCurrent() && owner.practice === this) probeReply(row)
        else throw cn.go2china.android.hk.core.HkSessionLost()

    // Re-read with the real profile decoder. Publish a complete replacement only after validation.
    @Synchronized
    private fun update(shown: Profile, change: (JsonObject, String) -> Unit): Profile {
        if (!owner.isCurrent() || owner.practice !== this) throw MeFailure(Issue.SESSION)
        val api = MeApi(owner)
        val current = api.profile()
        if (shown.updated != current.updated || shown.name != current.name || shown.birth != current.birth ||
            shown.help != current.help || shown.needs != current.needs || shown.other != current.other ||
            shown.minAge != current.minAge || shown.consents != current.consents) throw MeFailure(Issue.CONFLICT)
        val stamp = format.format((current.updated ?: Instant.parse("2026-12-01T00:00:00Z")).plusMillis(1))
        val next = row.deepCopy()
        change(next, stamp)
        if (next == row) return current
        next.addProperty("updated_at", stamp)
        if (!owner.isCurrent()) throw MeFailure(Issue.SESSION)
        row = next
        return api.profile()
    }

    override fun birth(shown: Profile, month: String?, preferredName: String?) = update(shown) { next, _ ->
        if (preferredName != null && preferredName !in names) throw MeFailure(Issue.INVALID)
        if (month != null) {
            if (month !in months) throw MeFailure(Issue.INVALID)
            if (!practiceAgeAllowed(month, now, shown.minAge)) throw MeFailure(Issue.UNDER_AGE)
            if (month == "2007-01") throw MeFailure(Issue.UNAVAILABLE)
        }
        next.addProperty("birth_year_month", month)
        if (preferredName != null) next.addProperty("preferred_name", preferredName)
    }

    override fun optional(
        shown: Profile, needs: Set<String>, other: String?, consentVersion: String?, help: Set<String>?,
    ) = update(shown) { next, stamp ->
        if (!this.needs.containsAll(needs) || help != null && !helpCodes.containsAll(help) ||
            other != null && ("other" !in needs || other !in otherOptions)) throw MeFailure(Issue.INVALID)
        val reworded = other != null && shown.other != other
        val added = !shown.needs.containsAll(needs) || reworded
        if (consentVersion != (if (added) PRACTICE_CONSENT else null)) throw MeFailure(Issue.CONSENT)
        val prior = next.list("needs").associate { it.obj().str("code") to it }
        val entries = JsonArray()
        for (code in this.needs) {
            if (code !in needs) continue
            val kept = prior[code]?.takeUnless { code == "other" && reworded }
            entries.add(kept ?: JsonObject().apply {
                addProperty("code", code)
                addProperty("consented_at", stamp)
                addProperty("consent_text_version", PRACTICE_CONSENT)
            })
        }
        next.add("needs", entries)
        next.addProperty("needs_other", other)
        if (help != null) next.add("help_with", JsonArray().apply { helpCodes.filter { it in help }.forEach { add(it) } })
    }
}
