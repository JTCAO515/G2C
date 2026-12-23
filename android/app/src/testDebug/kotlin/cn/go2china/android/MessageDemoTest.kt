package cn.go2china.android

import cn.go2china.android.hk.lio.LioSend
import java.io.IOException
import java.security.MessageDigest
import java.util.UUID
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class MessageDemoTest {
    @get:Rule val folder = TemporaryFolder()
    private val a = Owner.A
    private val b = Owner.B
    private val en = Language.EN
    private val zh = Language.ZH
    private fun store() = LocalStore(folder.root, en)

    @Test fun bilingualDefaultHistoryRestoresAfterRestartWithoutDuplicates() {
        val first = store().send(a, en.sampleQuestion(), en, false).account
        assertTrue(first.turns.single().answer.contains("History / Food / Nature"))
        store().switchTo(a, zh)
        val history = store().send(a, zh.sampleQuestion(), zh, false).account.turns
        assertTrue(history.last().answer.contains("历史 / 美食 / 自然"))
        assertEquals(first.turns.single(), history.first())
        assertEquals(2, history.map { it.mid }.distinct().size)
        assertEquals(history, store().open().account.turns)
    }

    @Test fun uncertainSendOnlyChecksOriginalBytesAndOwner() {
        val pending = store().send(a, zh.sampleQuestion(), zh, true).account.message!!
        val digest = MessageDigest.getInstance("SHA-256").digest(pending.body.encodeToByteArray())
            .joinToString("") { "%02x".format(it) }
        assertEquals(digest, pending.digest)
        val frozen = store().send(a, "another question", en, false).account
        assertTrue(frozen.turns.isEmpty())
        assertEquals(pending.id, frozen.message!!.id)
        assertEquals(pending.digest, frozen.message.digest)
        store().switchTo(b, en)
        assertEquals(Account(b), store().checkMessage(a, pending.id).account)
        assertEquals(Account(b), store().checkMessage(b, pending.id).account)
        store().send(b, "hotel", en, false)
        store().switchTo(a, en)
        assertEquals(pending.id, store().checkMessage(a, "unrelated").account.message!!.id)
        val confirmed = store().checkMessage(a, pending.id).account
        assertNull(confirmed.message)
        assertEquals(pending.id, confirmed.turns.single().mid)
        assertEquals(zh.sampleQuestion(), confirmed.turns.single().question)
        assertEquals(confirmed, store().checkMessage(a, pending.id).account)
        assertEquals("hotel", store().switchTo(b, en).account.turns.single().question)
    }

    @Test fun unresolvedMissingReceiptSurvivesColdStartAndDigestCorruptionFailsClosed() {
        val q = LioSend.create(UUID.randomUUID().toString(), "hotel", "en")
        store().update(a) { it.copy(message = PendingMessage(q.messageId, q.bytes.decodeToString(), q.digest)) }
        val unresolved = store().checkMessage(a, q.messageId)
        assertTrue(unresolved.missingReceipt)
        assertEquals(q.messageId, unresolved.account.message!!.id)
        assertTrue(store().send(a, "again", en, false).account.turns.isEmpty())
        assertThrows(IOException::class.java) {
            store().update(a) { it.copy(message = PendingMessage(q.messageId, q.bytes.decodeToString(), "0".repeat(64))) }
        }
    }

    @Test fun originalTripStillRequiresExplicitDecisionAfterMessageReadback() {
        val pending = store().send(a, "Move indoors, keep dinner", en, true).account
        assertNull(pending.journey!!.proposal)
        val received = store().checkMessage(a, pending.message!!.id).account
        assertEquals(1, received.journey!!.trip.version)
        assertNotNull(received.journey.proposal)
        assertEquals(received, store().open().account)
    }

    @Test fun latestPageKeepsEarlierLocalTurns() {
        repeat(21) { store().send(a, "Dinner $it", en, false) }
        val history = store().open().account.turns
        assertEquals(21, history.size)
        assertEquals("Dinner 0", history.first().question)
        assertEquals("Dinner 20", history.last().question)
    }
}
