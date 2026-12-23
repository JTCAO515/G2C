package cn.go2china.android

import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.security.MessageDigest
import java.time.Instant
import java.util.UUID

sealed interface DemoStep {
    data object Open : DemoStep
    data object Preview : DemoStep
    class Accept(val displayed: Review, val loseReply: Boolean) : DemoStep
    class Check(val id: String) : DemoStep
    class Restart(val verifiedId: String) : DemoStep
}

data class DemoView(
    val trip: Itinerary, val review: Review? = null, val id: String? = null,
    val verified: Boolean = false, val expired: Boolean = false, val missing: Boolean = false,
)

private const val ACCOUNT = "A"
private val epoch = Instant.parse("2026-12-23T10:00:00Z")
private enum class Stage { Ready, Intent, Committed, Verified }
private data class Record(val stage: Stage, val id: String? = null)

// A closed, single-replacement fixture. The local service and client share an atomic
// journal, but the client can only learn a commit from a matching receipt and GET.
class JourneyDemo(directory: File, private val afterIntent: () -> Unit = {}) {
    private val file = File(directory, "journey-A")
    private val raw = checkNotNull(javaClass.getResourceAsStream("/journey.json")).use { it.readBytes() }
    private val fingerprint = MessageDigest.getInstance("SHA-256").digest(raw)
    private val fixtures = response(raw)
    private val base = fixtures.field("current").obj().current(epoch)
    private val issued = fixtures.field("issued").obj()
    private val change = issued.replacement()
    private var client: JourneyProtocol? = null

    fun leave() { client = null }

    private fun record(): Record {
        if (Files.notExists(file.toPath())) return Record(Stage.Ready)
        return file.decode {
            require(readUTF() == ACCOUNT && ByteArray(32).also { readFully(it) }.contentEquals(fingerprint))
            val stage = Stage.valueOf(readUTF())
            val id = if (stage == Stage.Ready) null else readUTF().also {
                require("app-" + UUID.fromString(it.removePrefix("app-")) == it)
            }
            Record(stage, id)
        }
    }

    private fun save(record: Record) = file.encode {
        writeUTF(ACCOUNT)
        write(fingerprint)
        writeUTF(record.stage.name)
        record.id?.let { writeUTF(it) }
    }

    private fun protocol(): JourneyProtocol {
        val start = System.nanoTime()
        return JourneyProtocol { epoch.plusNanos(System.nanoTime() - start) }.apply { bind(ACCOUNT) }
    }

    private fun receipt(id: String): JsonObject = fixtures.field("receipt").obj().deepCopy().apply {
        addProperty("action_id", id)
    }

    private fun exchange(p: JourneyProtocol, request: Request, loseReply: Boolean = false): Outcome {
        val stored = record()
        val result = when (request.path) {
            "/v1/journey" -> {
                val saved = stored.stage == Stage.Committed || stored.stage == Stage.Verified
                fixtures.field(if (saved) "saved" else "current").obj()
            }
            "/v1/journey/proposals/confirmation", "/v1/journey/proposals/accept" -> {
                val body = response(checkNotNull(request.body))
                val expected = JsonObject().apply {
                    addProperty("journey_id", base.journeyId)
                    addProperty("proposal_ref", base.offers.single().ref)
                    add("op_ids", com.google.gson.JsonArray().apply { add(0) })
                }
                if (request.path.endsWith("/confirmation")) {
                    require(stored.stage == Stage.Ready && body == expected)
                    issued
                } else {
                    val id = requireNotNull(stored.id)
                    expected.addProperty("client_action_id", id)
                    expected.addProperty("confirmation", issued.text("confirmation"))
                    require(stored.stage == Stage.Intent && body == expected)
                    save(Record(Stage.Committed, id))
                    if (loseReply) return p.receive(ACCOUNT, request, null, null)
                    receipt(id)
                }
            }
            "/v1/journey/actions?id=${stored.id}" -> {
                if (stored.stage != Stage.Committed) return p.receive(ACCOUNT, request, 404, null)
                receipt(checkNotNull(stored.id))
            }
            else -> throw IOException("Unsupported offline journey request")
        }
        return p.receive(ACCOUNT, request, 200, result.toString().encodeToByteArray())
    }

    fun run(step: DemoStep): DemoView {
        val stored = record()
        val initial = DemoView(checkNotNull(base.trip))
        if (stored.stage == Stage.Verified) {
            if (step is DemoStep.Restart && step.verifiedId == stored.id) {
                save(Record(Stage.Ready))
                return run(DemoStep.Open)
            }
            val p = protocol()
            if (exchange(p, p.refresh()) != Outcome.Loaded) throw IOException("Invalid saved trip")
            return DemoView(checkNotNull(p.current?.trip), id = stored.id, verified = true)
        }
        if (stored.id != null) {
            if (step !is DemoStep.Check || step.id != stored.id) return initial.copy(id = stored.id)
            val p = protocol()
            p.resumeLookup(ACCOUNT, stored.id, base, change)
            return finish(p, stored.id, exchange(p, p.refresh()), checking = true)
        }
        if (step is DemoStep.Accept) {
            val p = client
            client = null
            if (p == null || p.review !== step.displayed) return initial.copy(expired = true)
            val call = try {
                p.accept(step.displayed)
            } catch (_: IllegalArgumentException) {
                return initial.copy(expired = true)
            }
            val id = response(checkNotNull(call.body)).text("client_action_id")
            save(Record(Stage.Intent, id))
            afterIntent()
            return finish(p, id, exchange(p, call, step.loseReply), checking = false)
        }
        val p = protocol()
        client = p
        if (exchange(p, p.refresh()) != Outcome.Loaded) throw IOException("Invalid current trip")
        val current = checkNotNull(p.current)
        if (step == DemoStep.Preview) {
            val result = exchange(p, p.confirmation(current.offers.single()))
            if (result != Outcome.ReviewReady) throw IOException("Invalid offline review")
        }
        return DemoView(checkNotNull(current.trip), p.review)
    }

    private fun finish(p: JourneyProtocol, id: String, outcome: Outcome, checking: Boolean): DemoView {
        if (outcome == Outcome.CheckOriginal) return DemoView(checkNotNull(base.trip), id = id, missing = checking)
        if (outcome != Outcome.ReadCurrent || exchange(p, p.refresh()) != Outcome.Verified) {
            throw IOException("Could not verify offline trip")
        }
        save(Record(Stage.Verified, id))
        return DemoView(checkNotNull(p.current?.trip), id = id, verified = true)
    }
}
