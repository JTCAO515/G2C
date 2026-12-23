package cn.go2china.android

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.me.ConsentKind
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.time.Instant
import java.util.UUID

internal const val PROBE_TRACE = "00000000-0000-4000-8000-000000000001"
private val headers = mapOf("Content-Type" to "application/json", "X-Request-ID" to PROBE_TRACE)
internal fun probeReply(body: JsonObject): HkResponse = HkResponse(200, body.toString().encodeToByteArray(), headers)
internal fun probeError(status: Int, reason: String) =
    HkResponse(status, """{"failure":"$reason"}""".encodeToByteArray(), headers)
internal fun probeJson(value: String) = response(value.encodeToByteArray())
internal fun probeExample(name: String): JsonObject =
    checkNotNull(ProbeClient::class.java.getResourceAsStream("/$name")).use { response(it.readBytes()) }

internal enum class ProbeMode { Empty, Beijing, Legacy }

/** No transport fallback. All simulated actions are confined to this one in-memory session. */
internal class ProbeClient(private val mode: ProbeMode = ProbeMode.Empty) : HkClient {
    override val scope = UUID.randomUUID().toString()
    @Volatile private var active = true
    override fun isCurrent() = active
    fun close() { active = false }

    private val trips by lazy { ProbeTrips() }
    private val messages by lazy { ProbeMessages(mode) }
    private val choices = mutableMapOf<ConsentKind, JsonObject>()

    @Synchronized
    override fun execute(request: HkRequest): HkResponse {
        if (!active) throw HkSessionLost()
        val result = try {
            val kind = ConsentKind.entries.singleOrNull { it.path == request.path }
            val answer = when {
                kind != null -> consent(kind, request)
                mode == ProbeMode.Beijing -> trips.reply(request) ?: messages.reply(request)
                else -> messages.reply(request)
            }
            answer ?: other(request) ?: probeError(404, "offline_fixture_unavailable")
        } catch (_: IllegalArgumentException) {
            probeError(400, "invalid_request")
        }
        if (!active) throw HkSessionLost()
        return result
    }

    private fun consent(kind: ConsentKind, request: HkRequest): HkResponse? {
        if (request.method == "PUT" && mode == ProbeMode.Beijing) {
            val body = response(requireNotNull(request.body))
            require(body.text("version") == kind.version && body.text("consent_text_version") == kind.copy)
            require(body.text("state") in setOf("granted", "withdrawn"))
            body.text("request_id")
            choices[kind] = JsonObject().apply {
                addProperty("version", kind.version)
                add("state", body["state"])
                addProperty("recorded", true)
                addProperty("changed_at", Instant.now().toString())
                addProperty("consent_text_version", kind.copy)
            }
        } else if (request.method != "GET") return null
        return probeReply(choices[kind] ?: probeJson(
            """{"version":"${kind.version}","state":"withdrawn","recorded":false,"changed_at":null,"consent_text_version":null}"""))
    }

    private fun other(request: HkRequest): HkResponse? {
        val json = when (request.method + " " + request.path) {
            "GET /v1/journey" -> """{"version":"journey.1","journey":null,"trip":null,"facts":null,"wishes":[],"proposals":[]}"""
            "POST /v1/tools/currency/rates" -> {
                require(response(requireNotNull(request.body)).text("version") == "CURRENCY.1")
                """{"version":"CURRENCY.1","source":"ECB","base":"EUR","date":"2026-12-22","rates":{"EUR":"1","USD":"1.25","CNY":"8.00"}}"""
            }
            "GET /v4/me/profile" ->
                """{"version":"ME-PROFILE.1","preferred_name":"River","birth_year_month":null,"help_with":[],"needs":[],"needs_other":null,"updated_at":"2026-12-10T10:00:00.000+00:00","min_age":18}"""
            "GET /v4/me/avatar" -> """{"version":"ME-AVATAR.1","avatar_id":"koi"}"""
            "GET /v4/me/memory-updates" -> """{"version":"ME-MEMORY-UPDATES.1","request_id":"$PROBE_TRACE","memory_updated_at":null}"""
            "GET /v3/memories?limit=20", "GET /v2/memories?limit=20" -> {
                if (choices[ConsentKind.MEMORY]?.text("state") != "granted") return probeError(403, "denied")
                val version = request.path[2]
                """{"version":"MEMORY-result.$version","request_id":"$PROBE_TRACE","items":[]}"""
            }
            else -> return null
        }
        return probeReply(probeJson(json))
    }
}
