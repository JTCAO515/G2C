package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.response
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException
import java.time.Instant

internal const val TRACE = "00000000-0000-4000-8000-000000000001"
internal const val TIME = "2026-12-10T10:00:00.000+00:00"
internal fun reply(body: String, status: Int = 200) = HkResponse(status,body.toByteArray(),
    mapOf("Content-Type" to "application/json","X-Request-ID" to TRACE))
internal fun answer(vararg fields: Pair<String, Any?>) = reply(bytes("request_id" to TRACE,*fields).decodeToString())
internal fun issue(expected: Issue, call: () -> Unit) {
    assertEquals(expected,assertThrows(MeFailure::class.java) { call() }.issue)
}
internal class Fixture : IsolatedMeClient {
    override fun withdrawal(version: Int, body: ByteArray) =
        HkRequest("POST","/v$version/memory-withdrawal-actions",body)
    override var scope = "fixture"
    var active = true
    val requests = mutableListOf<HkRequest>()
    var respond: (HkRequest) -> HkResponse = { throw IOException() }
    override fun isCurrent() = active
    override fun execute(request: HkRequest): HkResponse {
        requests += request
        if (request.method == "GET") assertNull(request.body) else {
            assertNotNull(request.body)
            assertEquals("application/octet-stream",request.contentType)
        }
        return respond(request)
    }
    val api = MeApi(this)
    fun grant() {
        respond = { reply(consent(ConsentKind.MEMORY)) }
        assertTrue(api.consent(ConsentKind.MEMORY).granted)
    }
}
internal fun consent(kind: ConsentKind, state: String = "granted") = """
    {"version":"${kind.version}","state":"$state","recorded":true,"changed_at":"$TIME","consent_text_version":"${kind.copy}"}
""".trimIndent()

class MeTest {
    private val f = Fixture()
    private val api = f.api
    private val profile = """{"version":"ME-PROFILE.1","preferred_name":"River","birth_year_month":null,"help_with":[],"needs":[],"needs_other":null,"updated_at":"$TIME","min_age":18}"""
    private val avatar = """{"version":"ME-AVATAR.1","avatar_id":"koi"}"""

    @Test fun profileAndAvatar() {
        f.respond = { reply(profile) }
        assertEquals("River",api.profile().name)
        assertEquals("/v4/me/profile",f.requests.last().path)
        val edit = ProfileEdit.Name(api,"River")
        api.profile(edit)
        assertEquals("PUT",f.requests.last().method)
        assertEquals(setOf("version","preferred_name"),response(f.requests.last().body!!).keySet())
        issue(Issue.STALE) { api.profile(edit) }
        issue(Issue.UNKNOWN) { api.profile(ProfileEdit.Name(api,null)) }
        f.respond = { reply("""{"failure":"under_min_age","min_age":18}""",422) }
        issue(Issue.UNDER_AGE) { api.profile(ProfileEdit.Birth(api,"2024-06")) }
        assertThrows(IllegalArgumentException::class.java) { api.profile(ProfileEdit.Needs(api,setOf("allergy"),null,null)) }
        f.respond = { reply(avatar) }
        assertEquals("koi",api.avatar())
        assertEquals("koi",api.avatar(AvatarEdit(api,"koi")))
        assertEquals("/v4/me/avatar",f.requests.last().path)
        f.respond = { reply(avatar.replace("koi","future")) }
        assertNull(api.avatar())
        issue(Issue.UNKNOWN) { api.avatar(AvatarEdit(api,null)) }
        f.respond = { answer("version" to "ME-MEMORY-UPDATES.1","memory_updated_at" to "2026-12-10T10:00:00.000000+00:00") }
        assertEquals(Instant.parse(TIME),api.memoryUpdate())
        assertEquals("/v4/me/memory-updates",f.requests.last().path)
    }

    @Test fun failClosed() {
        for (bad in listOf(profile.replace("18","true"),profile.replace("River",""),profile.replace("18","18,\"min_age\":19"),
            profile.replace("18","18,\"scope\":\"other\""),profile.replace("PROFILE.1","PROFILE.2"))) {
            f.respond = { reply(bad) }
            issue(Issue.INVALID_REPLY) { api.profile() }
        }
        for ((status,reason) in mapOf(401 to Issue.DENIED,403 to Issue.DENIED,404 to Issue.NOT_OPEN,
            409 to Issue.CONFLICT,429 to Issue.LIMIT,503 to Issue.UNAVAILABLE)) {
            f.respond = { reply("{}",status) }
            issue(reason) { api.profile() }
        }
        f.respond = { reply(profile).also { f.scope = "other" } }
        issue(Issue.SESSION) { api.profile() }
        issue(Issue.SESSION) { api.avatar() }
        val other = Fixture()
        issue(Issue.SESSION) { other.api.profile(ProfileEdit.Name(api,"River")) }
        assertTrue(other.requests.isEmpty())
    }

    @Test fun ordinaryClientKeepsSensitiveChangesIsolated() {
        val ordinary = MeApi(object : HkClient by f {})
        issue(Issue.ISOLATED_ONLY) { ordinary.avatar(AvatarEdit(ordinary,null)) }
        issue(Issue.ISOLATED_ONLY) { ordinary.profile(ProfileEdit.Name(ordinary,null)) }
        issue(Issue.ISOLATED_ONLY) { ordinary.consent(ConsentKind.MEMORY,ConsentChoice(ordinary,ConsentKind.MEMORY,false)) }
        assertTrue(f.requests.isEmpty())
    }

    @Test fun ordinaryClientUpdatesAndVerifies() {
        val ordinary = MeApi(object : HkClient by f {})
        f.respond = { reply(profile) }
        val name = ProfileEdit.Name(ordinary,"River")
        assertEquals("River",ordinary.profile(name).name)
        assertEquals("River",ordinary.profile().name)
        issue(Issue.STALE) { ordinary.profile(name) }
        f.respond = { reply(avatar) }
        assertEquals("koi",ordinary.avatar(AvatarEdit(ordinary,"koi")))
        assertEquals("koi",ordinary.avatar())
        val feedback = Feedback(ordinary,"synthetic","")
        f.respond = { req ->
            val raw = req.body!!
            answer("receipt" to mapOf("action_id" to response(raw).str("action_id"),"status" to "submitted",
                "submitted_at" to TIME,"input_sha256" to raw.sha(),"message_en" to "Feedback submitted.",
                "message_zh" to "反馈已提交。","source" to null))
        }
        assertEquals(Instant.parse(TIME),feedback.submit())
        assertFalse(ordinary.hasPendingFeedback())
        assertEquals(listOf("PUT","GET","PUT","GET","POST"),f.requests.map { it.method })
        assertTrue(f.requests.all { it.auth == HkAuth.Session })
    }

    @Test fun lateWriteAndTraceMismatch() {
        f.respond = { reply(profile).also { f.active = false } }
        issue(Issue.UNKNOWN) { api.profile(ProfileEdit.Name(api,"River")) }
        f.active = true
        f.respond = { answer("version" to "ME-MEMORY-UPDATES.1","memory_updated_at" to null).let {
            HkResponse(200,it.body,it.headers + ("X-Request-ID" to id()))
        } }
        issue(Issue.INVALID_REPLY) { api.memoryUpdate() }
    }

    @Test fun consentNeverRestoredByStaleRead() {
        for (kind in ConsentKind.entries) {
            f.respond = { reply(consent(kind)) }
            assertTrue(api.consent(kind).granted)
            assertEquals(kind.path,f.requests.last().path)
            assertTrue(api.consent(kind,ConsentChoice(api,kind,true)).granted)
            assertEquals("PUT",f.requests.last().method)
            f.respond = { reply(consent(kind).replace(kind.copy,"obsolete")) }
            assertTrue(api.consent(kind).outdated)
            f.respond = { reply(consent(kind,"withdrawn")) }
            assertFalse(api.consent(kind,ConsentChoice(api,kind,false)).granted)
        }
        val kind = ConsentKind.MEMORY
        f.respond = { reply(consent(kind)) }
        issue(Issue.UNKNOWN) { api.consent(kind) }
        issue(Issue.CONSENT) { api.memories() }
        assertTrue(api.consent(kind,ConsentChoice(api,kind,true)).granted)
        f.respond = { throw IOException() }
        issue(Issue.UNKNOWN) { api.consent(kind,ConsentChoice(api,kind,false)) }
        f.respond = { reply(consent(kind)) }
        issue(Issue.UNKNOWN) { api.consent(kind) }
        issue(Issue.CONSENT) { api.memories() }
    }

    @Test fun feedbackOriginal() {
        val feedback = Feedback(api,"synthetic","")
        issue(Issue.UNKNOWN) { feedback.submit() }
        issue(Issue.PENDING) { feedback.submit() }
        assertTrue(MeApi(f).hasPendingFeedback())
        val post = f.requests.single()
        assertEquals("/v1/feedback",post.path)
        val raw = post.body!!
        val action = response(raw).str("action_id")
        f.respond = { answer("receipt" to null) }
        issue(Issue.PENDING) { feedback.original() }
        assertEquals("/v1/feedback-action-receipts?action_id=$action",f.requests.last().path)
        fun receipt(hash: String) = answer("receipt" to mapOf("action_id" to action,"status" to "submitted",
            "submitted_at" to TIME,"input_sha256" to hash,"message_en" to "Feedback submitted.",
            "message_zh" to "反馈已提交。","source" to null))
        f.respond = { receipt("a".repeat(64)) }
        issue(Issue.INVALID_REPLY) { feedback.original() }
        f.respond = { receipt(raw.sha()) }
        assertEquals(Instant.parse(TIME),MeApi(f).checkFeedback())
        assertFalse(api.hasPendingFeedback())
        assertEquals(1,f.requests.count { it.method == "POST" })
        assertFalse(feedback.toString().contains("synthetic"))
    }

    @Test fun usageIsNeverBalance() {
        fun status(state: String, count: String?) = answer("attempt" to mapOf("attempt_id" to "a&b","operation_id" to "op",
            "run_id" to "r","status" to state,"unit" to "u","reserved_units" to "10","confirmed_units" to count,
            "confirmed_output" to count,"receipt_id" to if (count == null) null else "original","cancelled" to false,
            "exceeded" to true,"message_en" to "Status","message_zh" to "状态"))
        f.respond = { status("unknown",null) }
        assertNull(api.usage("a&b").confirmed)
        assertEquals("/v1/usage-attempt-status?attempt_id=a%26b",f.requests.single().path)
        f.respond = { status("unknown","0") }
        issue(Issue.INVALID_REPLY) { api.usage("a&b") }
        f.respond = { status("settled","0") }
        assertEquals("0",api.usage("a&b").confirmed)
        assertTrue(api.usage("a&b").exceeded)
        issue(Issue.INVALID_REPLY) { api.usage("other") }
    }
}
