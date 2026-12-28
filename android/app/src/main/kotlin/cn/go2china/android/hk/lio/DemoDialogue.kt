package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.util.concurrent.atomic.AtomicBoolean

// Assembly-only legacy envelope. Not selected by the traveler screen or used as a fallback.
internal class DemoDialogue(private val client: HkClient, private val id: String, text: String, language: String) {
    private val path = "/v1/demo-dialogue/messages"
    private val sent = AtomicBoolean()
    private val bytes = JsonObject().apply {
        require(language.isNotBlank())
        val wireLanguage = cn.go2china.android.i18n.G2CLocale.normalize(language).toLegacyBilingualWire()
        addProperty("version", "DEMO-dialogue-message.1")
        addProperty("message_id", mid(id))
        addProperty("text", bounded(text, 12000))
        addProperty("locale", wireLanguage)
    }.toString().toByteArray().also { require(it.size <= 16384) }

    class Receipt(val conversation: String, val run: String)

    private fun decode(request: HkRequest): Receipt? {
        val r = client.exchange(request).only("request_id version receipt")
        require(r.text("version") == "DEMO-dialogue-receipt.1")
        if (r.field("receipt").isJsonNull) return null
        val a = r.field("receipt").obj()
        require(a.text("message_id") == id && a.text("input_sha256") == digest(bytes))
        val conversation = a.text("conversation_id")
        require(conversation.matches(Regex("demo-dialogue-[a-f0-9]{32}")))
        return Receipt(conversation, a.text("run_id"))
    }

    fun send(): Receipt {
        require(sent.compareAndSet(false, true))
        return requireNotNull(decode(HkRequest("POST", path, bytes.copyOf())))
    }

    fun lookup() = decode(HkRequest("GET", query(path, "message_id" to id)))
}
