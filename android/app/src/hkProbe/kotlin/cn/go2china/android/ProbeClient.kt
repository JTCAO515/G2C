package cn.go2china.android

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.me.ConsentKind
import cn.go2china.android.hk.tools.ToolkitArrival
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import java.io.File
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

internal enum class ProbeMode(val zh: String, val en: String) {
    Today("北京 · 今天", "Beijing today"), Empty("空账号", "No trip"),
    Upcoming("北京与上海 · 行前", "Beijing & Shanghai"), Completed("已结束的北京行程", "Past trip to Beijing"),
    Beijing("北京 · 调整行程", "Change a Beijing stop"), Legacy("旧版消息预览", "Older chat preview"),
    Receipt("Lio · 回执中断", "Lio · Lost receipt"),
    Arrived("北京 · 今日抵达", "Beijing · Arrived today"),
    PreArrival("北京 · 明日抵达", "Beijing · Arriving tomorrow"),
    History("历史消息 · 45 条", "Chat history · 45 messages"),
    Recap("北京回顾 · 到访示例", "Beijing recap · sample visit"),
    FirstUse("初次资料 · 仅虚构选项", "Profile setup · fictional choices"),
    Conflict("北京 · 另一端已改行程", "Beijing · Conflicting trip edit"),
    Answers("Lio · 回答卡片", "Lio · Answer cards"),
    Progress("Lio · 等待和恢复", "Lio · Wait and resume"),
    Recovery("登录与恢复演练", "Sign-in and recovery"),
}

/** No transport fallback. Only the dedicated receipt scenario keeps a synthetic lookup across restarts. */
internal class ProbeClient(
    val mode: ProbeMode = ProbeMode.Empty,
    override val scope: String = UUID.randomUUID().toString(),
    privateDir: File? = null,
    history: HistorySample? = null,
) : HkClient {
    val practice = if (mode == ProbeMode.FirstUse) SampleProfile(this) else null
    val recovery = if (mode == ProbeMode.Receipt) ReceiptScenario(requireNotNull(privateDir), scope) else null
    fun arrival(tripId: String) = if (isCurrent() && mode == ProbeMode.Arrived) {
        trips.arrival?.takeIf { it.tripId == tripId }?.let {
            ToolkitArrival(this, it.tripId, it.day, it.verifiedAt, it.expiresAt, probeOnly = true)
        }
    } else null
    @Volatile private var active = true
    override fun isCurrent() = active
    fun close() { active = false }

    var failEarlier by mutableStateOf(false)
        private set

    fun toggleEarlierFailure() {
        if (isCurrent() && mode == ProbeMode.History) failEarlier = !failEarlier
    }

    private val emptyAccount = mode == ProbeMode.Empty || mode == ProbeMode.FirstUse || mode == ProbeMode.Answers
    private val trips by lazy { ProbeTrips(mode) }
    private val messages by lazy {
        if (mode == ProbeMode.History && history != null) history.forOwner(scope)
        else ProbeMessages(if (mode == ProbeMode.FirstUse) ProbeMode.Empty else mode, scope,
            if (mode == ProbeMode.Progress) trips.chatCard() else null)
    }
    private val profile = probeJson("""{"version":"ME-PROFILE.1","preferred_name":"River","birth_year_month":null,"help_with":[],"needs":[],"needs_other":null,"updated_at":"2026-12-10T10:00:00.000+00:00","min_age":18}""").apply {
        if (mode == ProbeMode.Empty && scope.startsWith("tf105-")) addProperty("preferred_name", "Sky")
    }
    private val avatar = probeJson("""{"version":"ME-AVATAR.1","avatar_id":"koi"}""")
    private val choices = mutableMapOf<ConsentKind, JsonObject>()

    @Synchronized
    override fun execute(request: HkRequest): HkResponse {
        if (!active) throw HkSessionLost()
        val result = try {
            val kind = ConsentKind.entries.singleOrNull { it.path == request.path }
            val answer = when {
                recovery != null && request.path.startsWith("/v4/lio/") -> recovery.exchange(request)
                kind != null -> consent(kind, request)
                !emptyAccount && mode != ProbeMode.Legacy -> trips.reply(request) ?: messages.reply(request)
                else -> messages.reply(request)
            }
            if (failEarlier && answer?.status == 200 && request.method == "GET" &&
                request.path.startsWith("/v4/lio/timeline?") &&
                request.path.substringAfter('?').split('&').any { it.startsWith("before=") }) {
                failEarlier = false
                probeError(503, "unavailable")
            } else answer ?: other(request) ?: probeError(404, "offline_fixture_unavailable")
        } catch (_: IllegalArgumentException) {
            probeError(400, "invalid_request")
        }
        if (!active) throw HkSessionLost()
        return result
    }

    private fun consent(kind: ConsentKind, request: HkRequest): HkResponse? {
        if (request.method == "PUT" && mode != ProbeMode.Legacy && !emptyAccount) {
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
            "GET /v4/me/profile" -> return practice?.read() ?: probeReply(profile)
            "GET /v4/me/avatar" -> return probeReply(avatar)
            "PUT /v4/me/profile", "PUT /v4/me/avatar" -> {
                val body = response(requireNotNull(request.body))
                val target = if (request.path.endsWith("/avatar")) avatar else profile
                if (target === profile && practice != null) return probeError(400, "invalid")
                require(body.field("version") == target.field("version"))
                val key = body.keySet().minus("version").singleOrNull()
                require(key in if (target === avatar) setOf("avatar_id") else setOf("preferred_name", "help_with"))
                target.add(key, body[key])
                if (target === profile) profile.addProperty("updated_at", Instant.now().toString())
                return probeReply(target)
            }
            "POST /v1/tools/translate", "POST /v1/tools/translate/image-layout",
            "POST /v1/tools/metro/nearby", "POST /v1/tools/nearby/search", "POST /v1/tools/nearby/reverse",
            "POST /v1/tools/taxi/search", "POST /v1/tools/taxi/estimate", "POST /v1/tools/menu/explain",
            "POST /v1/tools/transport/search", "POST /v1/tools/flights" -> return probeTool(request)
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
