package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.lio.v4.AnswerBlockV2Batch
import cn.go2china.android.hk.lio.v4.LioBlocks1Payload
import cn.go2china.android.hk.lio.v4.LioV4WireBlockExtractor
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.net.URLEncoder
import java.security.MessageDigest
import java.time.Instant
import java.util.concurrent.atomic.AtomicBoolean

internal fun digest(bytes: ByteArray) = MessageDigest.getInstance("SHA-256").digest(bytes)
    .joinToString("") { "%02x".format(it) }

internal fun bounded(value: String, limit: Int): String {
    require(value.isNotBlank() && '\u0000' !in value && value.toByteArray().size <= limit)
    require(value.toByteArray().decodeToString() == value)
    return value
}

internal fun mid(value: String) = bounded(value, 256)
internal fun cid(value: String) = value.also { require(it.matches(Regex("lio-dialogue-[a-f0-9]{32}"))) }

internal fun query(path: String, vararg params: Pair<String, Any?>): String {
    val fields = params.filter { it.second != null }.joinToString("&") { (k, v) ->
        k + "=" + URLEncoder.encode(v.toString(), "UTF-8").replace("+", "%20")
    }
    return if (fields.isEmpty()) path else "$path?$fields"
}

internal fun JsonObject.rawString(name: String): String {
    val s = field(name)
    require(s.isJsonPrimitive && s.asJsonPrimitive.isString)
    return s.asString.also { require(it.toByteArray().decodeToString() == it) }
}

internal fun JsonObject.only(names: String) = apply { require(keySet() == names.split(' ').toSet()) }
internal fun JsonObject.optional(name: String) = if (field(name).isJsonNull) null else text(name)
internal fun JsonObject.rows(name: String, max: Int): List<JsonObject> {
    val a = field(name)
    require(a.isJsonArray && a.asJsonArray.size() <= max)
    return a.asJsonArray.map { it.obj() }
}
internal fun JsonObject.numberAt(name: String, min: Long = 0): Long {
    val n = field(name)
    require(n.isJsonPrimitive && n.asJsonPrimitive.isNumber)
    return n.asString.toLong().also { require(it >= min) }
}
internal fun JsonObject.flag(name: String): Boolean {
    val b = field(name)
    require(b.isJsonPrimitive && b.asJsonPrimitive.isBoolean)
    return b.asBoolean
}

/** The original bytes are immutable. Never upgrade an old send to a newer endpoint. */
internal class LioSend private constructor(
    val messageId: String, private val raw: ByteArray, val version: Int,
) {
    val bytes get() = raw.copyOf()
    val digest = digest(raw)
    private val path = "/v$version/lio/messages"

    fun post() = HkRequest("POST", path, bytes, maxRequestBytes = 16384, maxResponseBytes = 65536)

    fun lookup() = original.lookup()
    fun confirm(body: ByteArray) = original.confirm(body)
    fun confirmLookup(body: ByteArray) = original.confirmLookup(body)
    val original = Original(messageId, digest, version)

    companion object {
        // Single default chat: intentionally omit both conversation selectors.
        fun create(messageId: String, text: String, language: String, version: Int = 4): LioSend {
            require(version in 1..4 && language.isNotBlank())
            val wireLanguage = cn.go2china.android.i18n.G2CLocale.normalize(language).toLegacyBilingualWire()
            val raw = JsonObject().apply {
                addProperty("version", "LIO-message.$version")
                addProperty("message_id", mid(messageId))
                addProperty("text", bounded(text, 12000))
                addProperty("locale", wireLanguage)
            }.toString().toByteArray()
            require(raw.size <= 16384)
            return LioSend(messageId, raw, version)
        }

        fun restore(messageId: String, bytes: ByteArray, version: Int = 4): LioSend {
            require(version in 1..4 && bytes.size <= 16384)
            val raw = bytes.copyOf()
            val r = response(raw).only("version message_id text locale")
            require(r.text("version") == "LIO-message.$version" && r.text("message_id") == mid(messageId))
            require(r.text("locale") in setOf("en", "zh"))
            bounded(r.text("text"), 12000)
            return LioSend(messageId, raw, version)
        }
    }
}

// Only LIO-timeline.4. Options can fill a visible draft, never trigger a write.
internal class ReplySection(
    val kind: Kind, val text: String, val group: ReplyGroup? = null,
    val exits: List<ReplyOption> = emptyList(),
) {
    val choices = group?.options?.map { it.label }.orEmpty()
    enum class Kind { Body, Emphasis, Question, Notice, Exits }

    fun plainText() = if (choices.isEmpty()) text else text + "\n" + choices.joinToString(" / ")
}

internal class LioMessage(
    val messageId: String, val text: String, val answer: String, val status: String,
    val failure: String?, val progress: String?, val sources: List<String>,
    val sections: List<ReplySection> = emptyList(),
    val activity: String? = null, val itinerary: ChatItinerary? = null,
    val citations: List<AnswerSource> = emptyList(),
    val blocks1: LioBlocks1Payload? = null,
    val answerBlocksV2: AnswerBlockV2Batch? = null,
) {
    val pending get() = status == "sending" || status == "answering"
}

internal class LioPage(
    val conversationId: String?, val messages: List<LioMessage>, val nextBefore: String?,
    val session: HkClient? = null,
) {
    val submitted = AtomicBoolean()
}

internal object LioWire {
    // blocks.1 is a stored effect. rich.3 is reserved, and v4 accepts only conversation_id/before.
    fun timeline(conversationId: String? = null, before: String? = null, version: Int = 4): HkRequest {
        require(version in 1..4)
        return HkRequest("GET", query("/v$version/lio/timeline",
            "conversation_id" to conversationId?.let(::cid), "before" to before?.let(::mid)),
            maxResponseBytes = 2_000_000)
    }

    fun decodeTimeline(
        body: ByteArray, expectedConversationId: String? = null, before: String? = null, version: Int = 4,
        session: HkClient? = null, locale: G2CLocale = G2CLocale.EN, now: Instant = Instant.now(),
    ): LioPage = decodePage(response(body), expectedConversationId, before, version, session, locale, now)

    internal fun decodePage(
        root: JsonObject, expectedConversationId: String?, before: String?, version: Int, session: HkClient?,
        locale: G2CLocale = G2CLocale.EN, now: Instant = Instant.now(),
    ): LioPage {
        val r = root.only("version conversation_id messages next_before")
        require(version in 1..4 && r.text("version") == "LIO-timeline.$version")
        val chat = r.optional("conversation_id")?.let(::cid)
        require(expectedConversationId == null || chat == expectedConversationId)
        val messages = r.rows("messages", 20).map { message(it, version, locale, now) }
        val ids = messages.map { it.messageId }
        val cursor = r.optional("next_before")
        require(ids.distinct().size == ids.size && ids.none { it == before })
        require(chat != null || messages.isEmpty())
        require(cursor == null || cursor == ids.firstOrNull())
        return LioPage(chat, messages, cursor, session)
    }

    private val v4OptionalStructuredFields = setOf(
        "blocks",
        "lio_blocks",
        "answer_blocks_v2",
        "answer_block_v2",
        "effects",
    )

    // Validate the plain answer against every ordered v4 section before projecting it.
    private fun message(r: JsonObject, version: Int, locale: G2CLocale, now: Instant): LioMessage {
        val common = "message_id text answer status failure activity sources trip memory"
        if (version == 4) {
            val requiredKeys = "$common segments question_groups profile notices exits progress".split(' ').toSet()
            val actualKeys = r.keySet()
            require(requiredKeys.all { it in actualKeys } && actualKeys.all { it in requiredKeys || it in v4OptionalStructuredFields })
        } else {
            r.only(common)
        }
        val status = r.text("status")
        val failure = r.optional("failure")
        require(when (status) {
            "failed" -> failure == "quota" || failure == "unavailable"
            "sending", "answering", "completed" -> failure == null
            else -> false
        })
        val activity = r.optional("activity")
        require(activity in setOf(null, "checking_places", "checking_weather", "checking_travel_information"))
        for (name in listOf("memory", "trip")) {
            val card = r.field(name)
            require(card.isJsonNull || (status == "completed" && card.isJsonObject))
        }
        val citations = r.rows("sources", 100).map { it.answerSource() }
        val answer = r.rawString("answer")
        require('\u0000' !in answer)
        val sections = if (version == 4) presentation(r, answer) else emptyList()
        val progress = if (version == 4) {
            r.field("progress").takeUnless { it.isJsonNull }?.obj()?.let {
                require(status == "sending" || status == "answering")
                when (it.text("kind")) {
                    "waiting" -> it.only("kind text")
                    "planning_started" -> require(it.only("kind text duration_days").numberAt("duration_days") in 1..366)
                    else -> throw IllegalArgumentException()
                }
                it.text("text")
            }
        } else null
        val (blocks1, answerBlocksV2) = if (version == 4 && status == "completed") {
            LioV4WireBlockExtractor.extractFromMessageObject(r, locale = locale, now = now)
        } else {
            null to null
        }
        return LioMessage(mid(r.text("message_id")), bounded(r.text("text"), 12000), answer,
            status, failure, progress, citations.map { it.title }, sections, activity,
            if (version == 4) r.field("trip").takeUnless { it.isJsonNull }?.obj()?.chatItinerary() else null,
            citations, blocks1, answerBlocksV2)
    }

    private fun presentation(r: JsonObject, answer: String): List<ReplySection> {
        r.rows("profile", 100)
        val parts = r.rows("segments", 32).map {
            val kind = when (it.text("purpose")) {
                "response" -> ReplySection.Kind.Body
                "summary", "direction" -> ReplySection.Kind.Emphasis
                "question" -> ReplySection.Kind.Question
                "notice" -> ReplySection.Kind.Notice
                else -> throw IllegalArgumentException()
            }
            ReplySection(kind, it.text("text"))
        }.toMutableList()
        val factors = mutableSetOf<String>()
        for (group in r.rows("question_groups", 4)) {
            val factor = group.only("factor_key question multiple options").text("factor_key")
            require(factors.add(factor))
            val options = group.rows("options", 4)
            require(options.size >= 3)
            parts += ReplySection(ReplySection.Kind.Question, group.text("question"),
                ReplyGroup(factor, group.flag("multiple"), replyOptions(options, factor)))
        }
        parts += r.rows("notices", 2).map { ReplySection(ReplySection.Kind.Notice, it.text("text")) }
        val exits = r.rows("exits", 4)
        if (exits.isNotEmpty()) {
            val buttons = replyOptions(exits)
            parts += ReplySection(ReplySection.Kind.Exits, buttons.joinToString(" / ") { it.label }, exits = buttons)
        }
        require(parts.isEmpty() || parts.joinToString("\n\n") { it.plainText() } == answer)
        return parts
    }
}

// Read-only recovery key. No user text, bearer or authority to submit a POST.
internal class Original(val messageId: String, val digest: String, val version: Int) {
    private val path = "/v$version/lio/messages"

    fun lookup(): HkRequest {
        require(version != 1) // no v1 lookup route
        return HkRequest("GET", query(path, "message_id" to messageId, "input_sha256" to digest),
            maxResponseBytes = 65536)
    }

    private fun receipt(r: JsonObject): String {
        r.only("version message_id conversation_id")
        require(r.text("version") == "LIO-message-receipt.$version" && r.text("message_id") == messageId)
        return cid(r.text("conversation_id"))
    }

    fun confirm(body: ByteArray): String {
        require(body.size <= 65536)
        return receipt(response(body))
    }

    fun confirmLookup(body: ByteArray): String? {
        require(version != 1 && body.size <= 65536)
        val root = response(body).only("version receipt")
        require(root.text("version") == "LIO-message-lookup.$version")
        return root.field("receipt").takeUnless { it.isJsonNull }?.let { receipt(it.obj()) }
    }
}
