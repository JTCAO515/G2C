package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.journey.response
import com.google.gson.JsonObject
import java.util.Base64

// Only use the current server-projected suggestion. Never reconstruct an offer from chat text.
internal class MemoryTag private constructor(
    private val api: MeApi, private val generation: Long, val text: String, private val target: String,
) {
    fun choose(choice: TagChoice): Suggestion {
        if (generation != api.requireMemory()) throw MeFailure(Issue.STALE)
        return Suggestion(api,target,choice == TagChoice.REMEMBER,this)
    }

    fun matches(session: MeApi, value: String) = api === session && value == target && generation == api.requireMemory()

    companion object {
        fun current(api: MeApi): List<MemoryTag> =
            api.send(HkRequest("GET","/v4/lio/timeline"),usesMemory = true) { page ->
                page.exact("version","conversation_id","messages","next_before").one("version","LIO-timeline.4")
                val rows = page.list("messages")
                require(rows.size() <= 20)
                val chat = page.optional("conversation_id")
                require(if (chat == null) rows.size() == 0 else chat.matches(Regex("lio-dialogue-[0-9a-f]{32}")))
                val ids = mutableSetOf<String>()
                val tags = mutableSetOf<String>()
                buildList {
                    for (row in rows) {
                        val message = row.obj()
                        val mid = message.str("message_id")
                        require(mid.toByteArray().size <= 256 && ids.add(mid))
                        val card = message.field("memory")
                        if (card.isJsonNull) continue
                        message.one("status","completed")
                        for (entry in card.obj().exact("tags").list("tags")) {
                            val tag = entry.obj().exact("id","kind","text","target")
                            val target = tag.str("target")
                            require(target.length <= 262144 && target.matches(Regex("[A-Za-z0-9_-]+")))
                            val original = response(Base64.getUrlDecoder().decode(target))
                            original.exact("message_id","job_id","attempt_id","candidate_id","expected_candidate_version",
                                "expected_memory_epoch","kind","text","occurred_at")
                            original.one("message_id",mid)
                            val candidate = original.one("candidate_id",tag.str("id"))
                            require(tags.add(candidate))
                            original.one("kind",tag.one("kind","fact","preference"))
                            original.one("text",tag.str("text"))
                            original.str("job_id"); original.str("attempt_id"); original.str("occurred_at")
                            original.number("expected_candidate_version"); original.number("expected_memory_epoch",0)
                            add(MemoryTag(api,api.requireMemory(),tag.str("text"),target))
                        }
                    }
                }
            }
    }
}
internal enum class TagChoice { REMEMBER, DISMISS }

internal class Suggestion(private val api: MeApi, target: String, remember: Boolean, reviewed: MemoryTag? = null) {
    private val action = "lio-memory-" + id()
    private val generation = api.requireMemory()
    private val body = bytes("version" to "LIO-memory-action.1", "action_id" to action,
        "operation" to if (remember) "remember" else "dismiss", "target" to target)
    private val proof = TagProof(action,generation,body,remember)
    init {
        if (!api.isolated && reviewed?.matches(api,target) != true) throw MeFailure(Issue.STALE)
        require(target.length in 1..262144 && target.matches(Regex("[A-Za-z0-9_-]+")))
    }

    fun submit() = api.send(HkRequest("POST","/v1/lio/memory/actions",body.copyOf()),action,
        usesMemory = true,generation = generation,proof = proof,decode = proof::decode)
    fun original() = api.readOriginal(proof)
}

internal class TagProof(private val action: String, private val generation: Long,
                        private val body: ByteArray, private val remember: Boolean) : MemoryProof {
    override fun read(api: MeApi) = api.send(HkRequest("POST","/v1/lio/memory/receipt",body.copyOf()),
        usesMemory = true,generation = generation,decode = ::decode)
    fun decode(j: JsonObject): String {
        j.exact("version","action_id","status").one("version","LIO-memory-action-receipt.1")
        j.one("action_id", action)
        val status = j.one("status","pending",if (remember) "remembered" else "dismissed")
        if (status == "pending") throw MeFailure(Issue.PENDING)
        return status
    }
}
