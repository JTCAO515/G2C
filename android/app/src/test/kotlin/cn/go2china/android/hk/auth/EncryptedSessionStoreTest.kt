package cn.go2china.android.hk.auth

import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.security.GeneralSecurityException
import java.time.Instant
import java.util.Base64
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import org.junit.Assert.*
import org.junit.Test

class EncryptedSessionStoreTest {
    private var now = Instant.parse("2026-10-10T12:00:00Z")
    private val subject = "m4-synthetic-demo-aaaaaaaaaaaa"
    private val otherSubject = "m4-synthetic-demo-bbbbbbbbbbbb"

    private class MemoryBlobs : AtomicBlobStore {
        var bytes: ByteArray? = null
        var failRead = false
        var failWrite = false
        var clears = 0

        override fun read(): ByteArray? {
            if (failRead) throw IOException("Read error")
            return bytes?.copyOf()
        }

        override fun writeAtomically(bytes: ByteArray) {
            if (failWrite) throw IOException("Write error")
            this.bytes = bytes.copyOf()
        }

        override fun clear() {
            clears++
            bytes = null
        }
    }

    private class MemoryKeys(var key: SecretKey? = generateKey()) : SessionCipherKeyProvider {
        var throwOnExisting = false
        var throwOnCreate = false
        var throwOnDelete = false
        var created = 0
        var deleteCalls = 0

        override fun getOrCreateKey(): SecretKey {
            if (throwOnCreate) throw GeneralSecurityException("Keystore unavailable")
            return key ?: generateKey().also { key = it; created++ }
        }

        override fun getExistingKey(): SecretKey? {
            if (throwOnExisting) throw GeneralSecurityException("Key invalidated")
            return key
        }

        override fun deleteKey() {
            deleteCalls++
            if (throwOnDelete) throw GeneralSecurityException("Delete failed")
            key = null
        }
    }

    private fun makeGrant(
        owner: String = subject,
        version: String = FORMAL_VERSION,
        ttl: Long = 3600,
        issuer: String = "https://local.g2c.invalid",
        aud: String = "g2c-local",
    ): Grant {
        fun part(raw: String) = Base64.getUrlEncoder().withoutPadding().encodeToString(raw.toByteArray())
        val issued = now.epochSecond
        val expires = issued + ttl
        val head = part("""{"alg":"RS256","kid":"local-dev"}""")
        val claims = part("""{"iss":"$issuer","aud":"$aud","sub":"$owner","iat":$issued,"nbf":$issued,"exp":$expires}""")
        return Grant(version, owner, "$head.$claims.unsigned", Instant.ofEpochSecond(expires), issued)
    }

    private fun scopeFor(grant: Grant) = authSha256("hk/${grant.version}/${grant.subject}")

    @Test fun saveAndRestoreRoundTripsValidGrantAndRedactsToString() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val store = EncryptedSessionStore(blobs, keys, { now })
        val grant = makeGrant()
        val scope = scopeFor(grant)

        assertTrue(store.save(grant, scope))
        val restored = store.restore(scope) as SessionRestoreResult.Restored
        assertEquals(grant.version, restored.grant.version)
        assertEquals(grant.subject, restored.grant.subject)
        assertEquals(grant.token, restored.grant.token)
        assertEquals(grant.expires, restored.grant.expires)
        assertEquals(scope, restored.scope)

        val env = PersistedGrantEnvelope(1, grant.version, grant.subject, grant.token,
            grant.expires.epochSecond, grant.issued, scope, now.epochSecond)
        assertFalse(env.toString().contains(grant.token))
        assertFalse(env.toString().contains(grant.subject))
    }

    @Test fun saveUsesFreshRandomIvAndNoPlaintextTokenInCiphertext() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val store = EncryptedSessionStore(blobs, keys, { now })
        val grant = makeGrant()
        val scope = scopeFor(grant)

        assertTrue(store.save(grant, scope))
        val first = blobs.bytes!!.copyOf()
        val rawText = first.toString(Charsets.ISO_8859_1)
        assertFalse(rawText.contains(grant.token))
        assertFalse(rawText.contains(grant.subject))
        assertTrue(store.save(grant, scope))
        val second = blobs.bytes!!.copyOf()
        assertFalse(first.contentEquals(second))
    }

    @Test fun corruptHeaderMagicOrTruncatedBlobClearsAndFailsClosed() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val store = EncryptedSessionStore(blobs, keys, { now })

        blobs.bytes = byteArrayOf(1, 2, 3)
        assertEquals(SessionRestoreResult.FailureReason.CORRUPT_ENVELOPE,
            (store.restore() as SessionRestoreResult.Failed).reason)
        assertNull(blobs.bytes)

        val grant = makeGrant()
        assertTrue(store.save(grant, scopeFor(grant)))
        blobs.bytes!![0] = 'X'.code.toByte()
        assertEquals(SessionRestoreResult.FailureReason.CORRUPT_ENVELOPE,
            (store.restore() as SessionRestoreResult.Failed).reason)
        assertNull(blobs.bytes)
    }

    @Test fun tamperedCiphertextAndAadFailDecryptionAndEraseBlob() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val store = EncryptedSessionStore(blobs, keys, { now })
        val grant = makeGrant()
        assertTrue(store.save(grant, scopeFor(grant)))
        blobs.bytes!![blobs.bytes!!.lastIndex] = (blobs.bytes!!.last().toInt() xor 0x01).toByte()
        assertEquals(SessionRestoreResult.FailureReason.DECRYPT_FAILED,
            (store.restore() as SessionRestoreResult.Failed).reason)
        assertNull(blobs.bytes)
    }

    @Test fun wrongKeyAndMissingKeyFailClosedWithoutCreatingNewKey() {
        val blobs = MemoryBlobs()
        val writerKeys = MemoryKeys()
        val writer = EncryptedSessionStore(blobs, writerKeys, { now })
        val grant = makeGrant()
        assertTrue(writer.save(grant, scopeFor(grant)))

        val wrongKeyStore = EncryptedSessionStore(blobs, MemoryKeys(generateKey()), { now })
        assertEquals(SessionRestoreResult.FailureReason.DECRYPT_FAILED,
            (wrongKeyStore.restore() as SessionRestoreResult.Failed).reason)
        assertNull(blobs.bytes)

        assertTrue(writer.save(grant, scopeFor(grant)))
        val missingKeys = MemoryKeys(null)
        val missingStore = EncryptedSessionStore(blobs, missingKeys, { now })
        assertEquals(SessionRestoreResult.FailureReason.KEY_UNAVAILABLE,
            (missingStore.restore() as SessionRestoreResult.Failed).reason)
        assertEquals(0, missingKeys.created)
        assertNull(blobs.bytes)

        assertTrue(writer.save(grant, scopeFor(grant)))
        writerKeys.throwOnExisting = true
        assertEquals(SessionRestoreResult.FailureReason.KEY_UNAVAILABLE,
            (writer.restore() as SessionRestoreResult.Failed).reason)
        assertNull(blobs.bytes)
    }

    @Test fun formatVersionMismatchClearsStoredBlob() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val store = EncryptedSessionStore(blobs, keys, { now })
        val grant = makeGrant()
        assertTrue(store.save(grant, scopeFor(grant)))
        blobs.bytes!![4] = 99
        assertEquals(SessionRestoreResult.FailureReason.VERSION_MISMATCH,
            (store.restore() as SessionRestoreResult.Failed).reason)
        assertNull(blobs.bytes)
    }

    @Test fun scopeMismatchClearsStoredBlob() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val store = EncryptedSessionStore(blobs, keys, { now })
        val grant = makeGrant(owner = subject)
        assertTrue(store.save(grant, scopeFor(grant)))

        val otherScope = scopeFor(makeGrant(owner = otherSubject))
        assertEquals(SessionRestoreResult.FailureReason.SCOPE_MISMATCH,
            (store.restore(expectedScope = otherScope) as SessionRestoreResult.Failed).reason)
        assertNull(blobs.bytes)
    }

    @Test fun expiredGrantClearsStoredBlob() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val store = EncryptedSessionStore(blobs, keys, { now })
        val grant = makeGrant(ttl = 60)
        assertTrue(store.save(grant, scopeFor(grant)))
        now = now.plusSeconds(60)
        assertEquals(SessionRestoreResult.FailureReason.EXPIRED,
            (store.restore() as SessionRestoreResult.Failed).reason)
        assertNull(blobs.bytes)
    }

    @Test fun saveFailureNeverWritesPlaintextAndClearsPreviousBlob() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val store = EncryptedSessionStore(blobs, keys, { now })
        val grant = makeGrant()
        assertTrue(store.save(grant, scopeFor(grant)))

        keys.throwOnCreate = true
        assertFalse(store.save(grant, authSha256("wrong-scope")))
        assertNull(blobs.bytes)

        keys.throwOnCreate = false
        assertTrue(store.save(grant, scopeFor(grant)))
        blobs.failWrite = true
        assertFalse(store.save(grant, scopeFor(grant)))
        assertNull(blobs.bytes)

        blobs.failWrite = false
        blobs.failRead = true
        assertEquals(SessionRestoreResult.FailureReason.STORAGE_ERROR,
            (store.restore() as SessionRestoreResult.Failed).reason)
    }

    @Test fun fileAtomicStoreWritesAndClearsTargetAndTempFiles() {
        val dir = Files.createTempDirectory("g2c-session-test").toFile()
        try {
            val target = File(dir, "session/session.enc")
            val temp = File(dir, "session/session.enc.tmp")
            val store = FileAtomicBlobStore(target)
            assertNull(store.read())
            store.writeAtomically(byteArrayOf(1, 2, 3, 4))
            assertArrayEquals(byteArrayOf(1, 2, 3, 4), store.read())
            assertFalse(temp.exists())
            temp.writeBytes(byteArrayOf(9))
            store.clear()
            assertFalse(target.exists())
            assertFalse(temp.exists())
            assertNull(store.read())
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test fun envelopeCodecRejectsDuplicateUnknownOrMalformedFields() {
        val grant = makeGrant()
        val valid = SessionEnvelopeCodec.encode(
            PersistedGrantEnvelope(1, grant.version, grant.subject, grant.token,
                grant.expires.epochSecond, grant.issued, scopeFor(grant), now.epochSecond),
        )
        assertTrue(SessionEnvelopeCodec.decode(valid).isSuccess)
        val asText = valid.toString(Charsets.UTF_8)
        assertTrue(SessionEnvelopeCodec.decode(asText.replace("}", ""","extra":1}""").toByteArray()).isFailure)
        assertTrue(SessionEnvelopeCodec.decode(asText.replace("}", ""","scope":"${scopeFor(grant)}"}""").toByteArray()).isFailure)
        assertTrue(SessionEnvelopeCodec.decode("{}".toByteArray()).isFailure)
    }

    @Test fun invalidJwtClaimsInsideEncryptedEnvelopeFailClosed() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val store = EncryptedSessionStore(blobs, keys, { now })
        val badGrant = makeGrant(issuer = "https://wrong.invalid")
        assertTrue(store.save(badGrant, scopeFor(badGrant)))
        assertEquals(SessionRestoreResult.FailureReason.INVALID_GRANT,
            (store.restore() as SessionRestoreResult.Failed).reason)
        assertNull(blobs.bytes)
    }

    @Test fun clearPerformsCryptographicKeyErasureAndSwallowsKeyDeletionFailure() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val store = EncryptedSessionStore(blobs, keys, { now })
        val grant = makeGrant()
        assertTrue(store.save(grant, scopeFor(grant)))
        assertEquals(0, keys.deleteCalls)

        store.clear()
        assertNull(blobs.bytes)
        assertEquals(1, keys.deleteCalls)
        assertNull(keys.key)

        assertTrue(store.save(grant, scopeFor(grant)))
        keys.throwOnDelete = true
        store.clear()
        assertNull(blobs.bytes)
        assertEquals(2, keys.deleteCalls)
    }

    @Test fun fileAtomicStoreOverwritesExistingBlobCleanly() {
        val dir = Files.createTempDirectory("g2c-session-overwrite").toFile()
        try {
            val target = File(dir, "session/session.enc")
            val temp = File(dir, "session/session.enc.tmp")
            val store = FileAtomicBlobStore(target)
            store.writeAtomically(byteArrayOf(1, 2, 3))
            store.writeAtomically(byteArrayOf(4, 5, 6, 7))
            assertArrayEquals(byteArrayOf(4, 5, 6, 7), store.read())
            assertFalse(temp.exists())
        } finally {
            dir.deleteRecursively()
        }
    }

    companion object {
        private fun generateKey(): SecretKey =
            KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
    }
}
