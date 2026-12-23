package cn.go2china.android.hk.tools

import cn.go2china.android.hk.tools.Field.*
import com.google.gson.JsonObject
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.text.Normalizer
import java.util.Base64

internal const val MAX_MEDIA = 3 * 1024 * 1024 - 4096
private const val MEDIA_BODY = 4 * 1024 * 1024

// Accept only the canonical single PCM chunk. Reject metadata, partial streams and oversized recordings.
internal fun wavePcm(wav: ByteArray, rate: Int): ByteArray {
    require(wav.size > 44 && wav.size % 2 == 0 && wav.size - 44 <= rate * 120)
    val bytes = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
    fun tag(expected: String) = require(ByteArray(expected.length).also { bytes.get(it) }.decodeToString() == expected)
    tag("RIFF")
    require(bytes.int == wav.size - 8)
    tag("WAVEfmt ")
    require(bytes.int == 16 && bytes.short.toInt() == 1 && bytes.short.toInt() == 1)
    require(bytes.int == rate && bytes.int == rate * 2 && bytes.short.toInt() == 2 && bytes.short.toInt() == 16)
    tag("data")
    require(bytes.int == wav.size - 44)
    return wav.copyOfRange(44, wav.size)
}

private fun Form.payload(): String {
    val bytes = requireNotNull(media)
    require(bytes.size in 8..MAX_MEDIA)
    if (tool == Tool.Speech) {
        wavePcm(bytes, 16000)
    } else {
        val (w, h) = requireNotNull(dimensions)
        require(w in 15..2048 && h in 15..2048 && w * h in 3072..4194304)
        require(bytes[0] == (-1).toByte() && bytes[1] == (-40).toByte() && bytes[2] == (-1).toByte() &&
            bytes[bytes.size - 2] == (-1).toByte() && bytes.last() == (-39).toByte())
    }
    return Base64.getEncoder().encodeToString(bytes)
}

private fun checkBox(row: JsonObject, width: Int, height: Int) {
    val p = row.list("location", 8).mapIndexed { index, value ->
        value.integer(0..if (index % 2 == 0) width else height)
    }
    require(p.size == 8)
    for (i in 0..6 step 2) {
        fun d(j: Int) = p[(i + j + 2) % 8] - p[(i + j) % 8]
        require(d(0) * d(3) > d(1) * d(2))
    }
}

internal fun Form.languageTool(): Spec {
    if (tool == Tool.Menu) return Spec("menu/explain", "MENU.1", obj("media" to payload()), maxBody = MEDIA_BODY) { menu(it) }
    val source = this[Source]
    if (tool == Tool.Speak) {
        return Spec("tts", "TTS.1", obj("text" to this[Words].checked(280), "language" to source),
            maxReply = 2500000) { error("WAV response expected") }
    }
    val layout = tool == Tool.Layout
    val kind = when (tool) {
        Tool.Translate -> "text"
        Tool.Speech -> "speech"
        else -> "image"
    }
    val fields = obj("source_lang" to source, "target_lang" to if (source == "zh") "en" else "zh", "kind" to kind)
    if (kind == "text") fields.addProperty("text", this[Words].checked(4000))
    else fields.addProperty("media", payload())
    return Spec(if (layout) "translate/image-layout" else "translate", if (layout) "IMAGE-LAYOUT.1" else "TRANSLATION.1",
        fields, maxBody = MEDIA_BODY) { body ->
        if (layout) {
            require(dimensions == (body.int("image_width", 15..2048) to body.int("image_height", 15..2048)))
        } else body.expect("kind", kind)
        val items = body.rows("items", if (kind == "image") 24 else 1)
        if (kind == "text") require(items.size == 1)
        Report(items.map { row ->
            if (layout) checkBox(row, dimensions!!.first, dimensions.second)
            val original = row.text("source_text", 4000)
            if (kind == "text") require(original == this[Words])
            val output = row.text("translated_text", 16000)
            Card("$original\n$output", translation = Translation(original, output))
        })
    }
}

private val ingredients = mapOf(
    "pork" to "猪肉", "beef" to "牛肉", "lamb" to "羊肉", "poultry" to "禽肉", "fish" to "鱼",
    "shellfish" to "虾蟹贝类", "peanut" to "花生", "tree_nut" to "坚果", "egg" to "蛋", "dairy" to "奶制品",
    "gluten" to "麸质", "soy" to "大豆", "sesame" to "芝麻", "alcohol" to "酒",
    "coriander" to "香菜", "animal_broth" to "肉汤",
)
private val assurance = Regex(
    """安全|不含|素食|全素|纯素|清真|无(?:花生|坚果|海鲜|虾|蟹|鱼|蛋|奶|麸质|麦|大豆|芝麻|酒|猪|牛|羊|肉|过敏)|""" +
        """\b(?:safe|free of|vegetarians?|vegans?|halal|[a-z]+[- ]free|does not contain|doesn't contain|contains no|""" +
        """no (?:pork|beef|meat|nuts?|peanuts?|shellfish|fish|eggs?|dairy|milk|gluten|wheat|soy|sesame|alcohol))\b""",
    RegexOption.IGNORE_CASE,
)
private val price = Regex("""¥?\s*\d{1,4}(\.\d{1,2})?\s*元?\s*(/\s*[份位例斤只个碗盘杯瓶两串])?""")

private fun Form.menu(body: JsonObject): Report {
    val ids = mutableSetOf<String>()
    val warning = say("识别可能有误，未列出的配料也可能存在。过敏请向店员确认。",
        "Ingredients may be missing or misread. Confirm allergies with staff.")
    val note = if (body.flag("truncated")) say("仅识别部分菜单", "Partial menu") + "\n" else ""
    val cards = body.rows("items", 30).map { row ->
        val id = row.text("id")
        require(id.matches(Regex("l[0-9]+")) && ids.add(id))
        row.field("price_text")
        val printed = row.optional("price_text", 60)?.also { require(price.matches(it.trim())) }
        when (row.text("kind")) {
            "unclear" -> Card(say("看不清，请向店员确认", "Unclear. Ask staff."))
            "dish" -> {
                val spice = row.field("spice").takeUnless { it.isJsonNull }?.integer(0..3)
                val evidence = row.block("contains").entrySet().associate { (name, certainty) ->
                    require(name in ingredients)
                    name to when (certainty.str()) {
                        "likely" -> MenuCertainty.LIKELY
                        "possible" -> MenuCertainty.POSSIBLE
                        else -> throw IllegalArgumentException("Unknown menu certainty")
                    }
                }
                val tags = evidence.keys.map { name -> say(ingredients.getValue(name), name.replace('_', ' ')) }
                val summary = row.field("summary_$language").str(if (language == "zh") 60 else 160, allowEmpty = true)
                val names = listOf(row.text("name_zh", 60), row.text("name_en", 160))
                require((names + summary).none { assurance.containsMatchIn(Normalizer.normalize(it, Normalizer.Form.NFKC)) })
                val contains = if (tags.isEmpty()) null else say("可能含有 ", "May contain ") + tags.joinToString()
                Card((names + listOfNotNull(summary.takeIf { it.isNotBlank() }, printed, contains)).joinToString("\n"),
                    dish = Dish(names.first(), printed, spice, evidence))
            }
            else -> throw IllegalArgumentException()
        }
    }
    return Report(listOf(Card(note + warning)) + cards.ifEmpty { listOf(Card(say("未识别到菜品", "No dishes recognized"))) })
}
