package cn.go2china.android.hk.lio

import cn.go2china.android.journey.*
import com.google.gson.JsonObject

internal class ReplyOption(val id: String, val label: String, val prompt: String)
internal class ReplyGroup(val key: String, val multiple: Boolean, val options: List<ReplyOption>)
internal class TripStop(val id: String, val label: String, val time: String?)
internal class ChatItinerary(
    val title: String, val days: List<List<TripStop>>, val revision: Revision, val contentVersion: String,
)
internal enum class Portrait { Idle, Thinking, Searching, Speaking }

internal fun LioMessage.portrait() = when {
    !pending -> Portrait.Idle
    activity != null -> Portrait.Searching
    status == "answering" && answer.isNotBlank() -> Portrait.Speaking
    status == "answering" -> Portrait.Thinking
    else -> Portrait.Idle
}

private val identifier = Regex("[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
private val control = Regex("[\\x00-\\x1f\\x7f-\\x9f\\u2028\\u2029]")

internal fun replyOptions(rows: List<JsonObject>, factor: String? = null): List<ReplyOption> {
    val options = rows.map {
        it.only("id display_text send_text")
        val id = it.text("id")
        require(identifier.matches(id) && (factor == null || id.startsWith("$factor.")))
        val label = it.text("display_text")
        val prompt = it.text("send_text")
        for (text in listOf(label, prompt)) {
            require(text.codePointCount(0, text.length) <= 500 && !control.containsMatchIn(text))
            require(text.encodeToByteArray().decodeToString() == text)
        }
        ReplyOption(id, label, prompt)
    }
    require(options.distinctBy { it.id }.size == options.size)
    return options
}

// Bound to a single verified message snapshot. A new snapshot cannot inherit the old selections.
internal class QuestionChoices(private val groups: List<ReplyGroup>) {
    fun toggle(selected: Set<String>, group: ReplyGroup, option: ReplyOption): Set<String> {
        require(group in groups && option in group.options)
        if (option.id in selected) return selected - option.id
        val retained = if (group.multiple) selected else selected - group.options.map { it.id }.toSet()
        return retained + option.id
    }

    fun jointReply(selected: Set<String>) = groups.flatMap { it.options }
        .filter { it.id in selected }.joinToString("\n") { it.prompt }
}

// A read-only summary. No trip write, coordinates, route, ticket or booking can be inferred from it.
internal fun JsonObject.chatItinerary(): ChatItinerary {
    val rich = when (text("version")) {
        "LIO-trip-card.3" -> true
        "LIO-trip-card.2" -> false
        else -> throw IllegalArgumentException()
    }
    require(identifier.matches(text("trip_id")) && sha.matches(text("content_sha256")))
    val revision = Revision(text("trip_id"), numberAt("trip_version", 1), text("content_sha256"))
    val content = text("content_version")
    require(if (rich) content == "structured.4" else content in setOf("structured.1","structured.2","structured.3"))
    val seen = mutableSetOf<String>()
    val days = rows("days", 366).mapIndexed { index, day ->
        if (rich) require(day.numberAt("day_index") == index + 1L)
        day.rows("items", 60).map { item ->
            val id = item.text("item_id")
            require(identifier.matches(id) && seen.add(id))
            val time = item.optional("start_time")
            require(time == null || time.matches(Regex("(?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9])?")))
            TripStop(id, item.text("label"), time)
        }
    }
    require(days.isNotEmpty())
    return ChatItinerary(text("title"), days, revision, content)
}

// 105 foreground pacing. The bounded Android observation stops on a read failure or after one minute.
internal class ReplySchedule {
    class Step(val waitMs: Long, val probe: Boolean)

    private var length = 0
    private var lastGrowth = 0L
    private var lastRead = 0L

    fun next(message: LioMessage, elapsedMs: Long): Step? {
        if (!message.pending || elapsedMs >= 60_000L) return null
        val streaming = message.status == "answering" || message.answer.isNotEmpty()
        if (message.answer.length > length) {
            length = message.answer.length
            lastGrowth = elapsedMs
        }
        if (!streaming && elapsedMs - lastRead < 2_000L) return Step(650L, true)
        lastRead = elapsedMs
        val quiet = elapsedMs - lastGrowth
        return Step(when {
            elapsedMs < 3_000L && !streaming -> 650L
            quiet < 3_000L -> 700L
            quiet < 8_000L -> 1_000L
            else -> 2_000L
        }, false)
    }
}
