package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.HkSessionLost
import java.io.IOException
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import kotlinx.coroutines.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class LocalDraftTest {
    @get:Rule val temp = TemporaryFolder()
    private val owner = Fake("account-a")
    private val other = Fake("account-b")
    private val keys = mutableMapOf<String, SecretKey>()
    private fun vault(client: Fake = owner) = LocalDraft(client, temp.root) { alias, create ->
        keys[alias] ?: if (create) {
            KeyGenerator.getInstance("AES").generateKey().also { keys[alias] = it }
        } else throw IOException("Missing key")
    }

    @Test fun finalEditSurvivesDebounceAndImmediateFlush() = runBlocking {
        assertEquals(300L, DRAFT_DELAY_MS)
        val draft = ChatDraft(vault(), this)
        draft.restore()
        draft.change("earlier")
        draft.change("最新草稿")
        assertTrue(temp.root.listFiles()!!.isEmpty())
        coroutineContext.job.children.toList().joinAll()
        assertEquals("最新草稿", vault().restore())
        draft.change("before leaving")
        assertTrue(draft.flush())
        coroutineContext.job.children.toList().joinAll()
        assertEquals("before leaving", vault().restore())
        assertFalse(temp.root.listFiles()!!.single().readBytes().decodeToString().contains("before leaving"))
        assertEquals(0, owner.requests.size)
    }

    @Test fun staleFlushCannotOverwriteAReplacementOrResurrectASentDraft() = runBlocking {
        val v = vault()
        val old = v.edit("first")
        v.edit("second")
        v.flush(old)
        assertEquals("", vault().restore())
        v.flush()
        val draft = ChatDraft(vault(), this)
        draft.restore()
        assertEquals("second", draft.text)
        draft.change("ready to submit")
        assertTrue(draft.takeForSend())
        assertEquals("", draft.text)
        coroutineContext.job.children.toList().joinAll()
        assertEquals("", vault().restore())
        assertTrue(owner.requests.isEmpty())
    }

    @Test fun accountAndKeyBindingSurviveColdStart() {
        val a = vault()
        a.edit("A"); a.flush()
        val fileA = temp.root.listFiles()!!.single()
        assertEquals("", vault(other).restore())
        val b = vault(other)
        b.edit("B"); b.flush()
        assertEquals("A", vault(Fake("account-a")).restore())
        assertEquals("B", vault(Fake("account-b")).restore())
        val fileB = temp.root.listFiles()!!.single { it != fileA }
        fileB.writeBytes(fileA.readBytes())
        assertThrows(IOException::class.java) { vault(other).restore() }
        val ciphertext = fileA.readBytes()
        fileA.writeBytes(ciphertext.apply { this[lastIndex] = (last().toInt() xor 1).toByte() })
        assertThrows(IOException::class.java) { vault().restore() }
        keys.clear()
        assertThrows(IOException::class.java) { vault().restore() }
        assertTrue(keys.isEmpty())
    }

    @Test fun revokedClientAndUnavailableStorageDoNotAuthorizeSend() {
        val v = vault()
        v.edit("revoked")
        owner.active = false
        assertThrows(HkSessionLost::class.java) { v.flush() }
        assertThrows(HkSessionLost::class.java) { v.restore() }
        assertEquals("", vault(other).restore())
        runBlocking {
            val draft = ChatDraft(vault(other), this)
            draft.restore()
            draft.change("safe")
            assertTrue(draft.flush())
            val record = temp.root.listFiles()!!.single()
            record.writeBytes(byteArrayOf(1))
            assertFalse(draft.takeForSend())
            assertEquals("safe", draft.text)
            coroutineContext.job.children.toList().joinAll()
            assertTrue(draft.failed)
            val reopened = ChatDraft(vault(other), this)
            reopened.restore()
            assertFalse(reopened.ready)
            assertTrue(reopened.failed)
            assertTrue(other.requests.isEmpty())
        }
    }

    @Test fun lateRefusalCannotReplaceNewText() = runBlocking {
        val draft = ChatDraft(vault(), this)
        draft.restore()
        draft.change("first")
        assertTrue(draft.takeForSend())
        assertTrue(draft.returnRejected("first"))
        assertEquals("first", vault().restore())
        assertTrue(draft.takeForSend())
        draft.change("next")
        assertFalse(draft.returnRejected("first"))
        assertTrue(draft.flush())
        assertEquals("next", vault().restore())
    }
}
