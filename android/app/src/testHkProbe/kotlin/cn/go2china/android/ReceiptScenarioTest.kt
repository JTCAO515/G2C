package cn.go2china.android

import cn.go2china.android.hk.auth.*
import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.lio.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.IOException
import java.time.Instant
import java.util.Base64

class ReceiptScenarioTest {
    @get:Rule val folder = TemporaryFolder()
    private val originalCalls = mutableListOf<HkRequest>()
    private fun recipient(owner: String = "lost-example") = ProbeClient(ProbeMode.Receipt, owner, folder.root)
    private fun observed(client: HkClient) = object : HkClient by client {
        override fun execute(request: HkRequest): HkResponse {
            originalCalls += request
            return client.execute(request)
        }
    }

    @Test fun disconnectedRestartSwitchAndLateReceiptUseOneOriginalOnly() {
        val first = recipient()
        val initial = LioChat(observed(first), folder.root)
        val empty = initial.refresh().page!!
        assertThrows(IOException::class.java) { initial.send("dinner", "en", empty) }
        val original = first.recovery!!.evidence!!
        assertEquals(1, original.accepted)
        assertEquals(0, original.reads)
        assertEquals(LioChat.Notice.Unknown, initial.send("help", "en", empty).notice)
        assertEquals(LioChat.Notice.Unknown, initial.refresh().notice)
        assertEquals(1, first.recovery!!.evidence!!.reads)
        first.close()
        val b = recipient("other")
        assertTrue(LioChat(b, folder.root).refresh().page!!.messages.isEmpty())
        assertNull(b.recovery!!.evidence)
        val restarted = recipient()
        val chat = LioChat(observed(restarted), folder.root)
        assertEquals(LioChat.Notice.Unknown, chat.refresh().notice)
        assertEquals(2, restarted.recovery!!.evidence!!.reads)
        val restored = chat.refresh().page!!
        assertEquals(original.id, restored.messages.single().messageId)
        assertEquals("dinner", restored.messages.single().text)
        assertNull(Recovery(restarted, folder.root).load())
        assertEquals(1, chat.refresh().page!!.messages.size)
        val write = originalCalls.single { it.method == "POST" }
        assertEquals(original.hash, digest(write.body!!))
        val queries = originalCalls.filter { it.path.contains("input_sha256=") }
        assertEquals(3, queries.size)
        assertTrue(queries.all { it.method == "GET" && it.body == null &&
            it.path == "/v4/lio/messages?message_id=${original.id}&input_sha256=${original.hash}" })
        assertEquals(1, LioChat(recipient(), folder.root).refresh().page!!.messages.size)
    }

    @Test fun noFreeTextOrFallbackSubmissionAndWrongDigestCannotAdvanceTheFixture() {
        val client = recipient()
        val chat = LioChat(client, folder.root)
        val page = chat.refresh().page!!
        val refused = chat.send("not a fixture", "en", page)
        assertEquals(LioChat.Notice.Refused, refused.notice)
        assertNull(Recovery(client, folder.root).load())
        assertNull(client.recovery!!.evidence)
        assertThrows(IOException::class.java) { chat.send("求助", "zh", chat.refresh().page!!) }
        val original = Recovery(client, folder.root).load()!!.key
        val foreign = Original(original.messageId, "0".repeat(64), 4)
        assertEquals(409, client.execute(foreign.lookup()).status)
        assertEquals(0, client.recovery!!.evidence!!.reads)
        assertEquals(409, client.execute(LioSend.create(original.messageId, "求助", "zh").post()).status)
        assertEquals(1, client.recovery!!.evidence!!.accepted)
        for (file in folder.root.listFiles()!!) {
            val text = file.readText()
            assertFalse(text.contains("not a fixture"))
            assertFalse(text.contains("求助"))
        }
    }

    @Test fun aLateReadAfterAccountReplacementCannotSettleOrPublishAResponse() {
        val source = recipient()
        var retire = false
        val delayed = object : HkClient by source {
            override fun execute(request: HkRequest): HkResponse {
                val reply = source.execute(request)
                if (retire) source.close()
                return reply
            }
        }
        val chat = LioChat(delayed, folder.root)
        assertThrows(IOException::class.java) { chat.send("晚餐", "zh", chat.refresh().page!!) }
        repeat(2) { assertEquals(LioChat.Notice.Unknown, chat.refresh().notice) }
        retire = true
        assertThrows(HkSessionLost::class.java) { chat.refresh() }
        val next = recipient()
        assertNotNull(Recovery(next, folder.root).load())
        val other = recipient("new-user")
        assertTrue(LioChat(other, folder.root).refresh().page!!.messages.isEmpty())
        assertEquals("晚餐", LioChat(next, folder.root).refresh().page!!.messages.single().text)
    }

    @Test fun anUnreadableRecordNeverReturnsSuccessOrAcceptsASecondMessage() {
        val client = recipient()
        val chat = LioChat(client, folder.root)
        val page = chat.refresh().page!!
        assertThrows(IOException::class.java) { chat.send("help", "en", page) }
        val record = folder.root.listFiles()!!.single { it.name.startsWith("receipt-demo-") }
        record.writeText("{}")
        val reopened = LioChat(recipient(), folder.root)
        assertEquals(LioChat.Notice.Unknown, reopened.refresh().notice)
        assertNotNull(Recovery(client, folder.root).load())
        assertEquals(LioChat.Notice.Unknown, chat.send("help", "en", page).notice)
    }

    // Extend the C-line fake transport tests across the Lio recovery boundary.
    // There is no disk credential and no HTTP transport, including after reconstruction.
    @Test fun sessionDenialThenFreshAuthenticationDoesNotResubmitTheLostWrite() {
        val now = Instant.parse("2026-12-23T00:00:00Z")
        val server = recipient("synthetic-login")
        var deny = false
        var writes = 0
        val transport = HkTransport { request, authorize ->
            assertEquals(request.auth == HkAuth.Session, authorize() != null)
            when (request.path) {
                OPTIONS -> probeReply(probeJson("""{"version":"ACCOUNT-signin-options.1","methods":["password"]}"""))
                SESSIONS -> fixtureGrant(now)
                else -> {
                    if (request.method == "POST") writes++
                    if (deny) HkResponse(401, byteArrayOf()) else server.execute(request)
                }
            }
        }
        fun login(session: HkSession): HkClient {
            val start = session.begin()
            assertEquals(AuthResult.READY, start.discover())
            assertEquals(AuthResult.SIGNED_IN, start.password("sample@example.invalid", "fixture-only"))
            return session.client!!
        }
        val session = HkSession(transport) { now }
        val original = login(session)
        val chat = LioChat(original, folder.root)
        assertThrows(IOException::class.java) { chat.send("help", "en", chat.refresh().page!!) }
        deny = true
        assertThrows(HkSessionLost::class.java) { chat.refresh() }
        assertNull(session.client)
        assertTrue(session.expired)
        val next = HkSession(transport) { now }
        assertNull(next.client)
        deny = false
        val authenticated = login(next)
        assertNotSame(original, authenticated)
        assertEquals(original.scope, authenticated.scope)
        val resumed = LioChat(authenticated, folder.root)
        repeat(2) { assertEquals(LioChat.Notice.Unknown, resumed.refresh().notice) }
        assertEquals("help", resumed.refresh().page!!.messages.single().text)
        assertEquals(1, writes)
    }

    private fun fixtureGrant(now: Instant): HkResponse {
        fun part(value: String) = Base64.getUrlEncoder().withoutPadding().encodeToString(value.encodeToByteArray())
        val owner = "m4-synthetic-demo-" + "c".repeat(12)
        val issued = now.epochSecond
        val end = now.plusSeconds(600)
        val header = part("""{"alg":"RS256","kid":"local-dev"}""")
        val claims = part("""{"iss":"https://local.g2c.invalid","aud":"g2c-local","sub":"$owner","iat":$issued,"nbf":$issued,"exp":${end.epochSecond}}""")
        return probeReply(probeJson("""{"version":"ACCOUNT-session.1","access_token":"$header.$claims.unsigned","subject":"$owner","expires_at":"$end"}"""))
    }
}
