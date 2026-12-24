package cn.go2china.android.hk.auth

import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.security.AlgorithmParameters
import java.security.GeneralSecurityException
import java.security.InvalidAlgorithmParameterException
import java.security.Key
import java.security.Provider
import java.security.SecureRandom
import java.security.spec.AlgorithmParameterSpec
import java.time.Instant
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.CipherSpi
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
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

    private class RecordingKeyMintCipher(
        private val generatedIvs: ArrayDeque<ByteArray?> = ArrayDeque(),
    ) {
        var encryptInitWithoutParams = 0
        var encryptInitWithParams = 0
        var decryptInitWithParams = 0
        val emittedIvs = mutableListOf<ByteArray>()

        @Suppress("DEPRECATION")
        private val provider = object : Provider("SimulatedKeyMint", 1.0, "Simulated AndroidKeyStore") {}

        fun newCipher(): Cipher {
            val spi = object : CipherSpi() {
                private val delegate = Cipher.getInstance("AES/GCM/NoPadding")
                private var overrideIv: ByteArray? = null
                private var returnNullIv = false

                override fun engineSetMode(mode: String?) = Unit
                override fun engineSetPadding(padding: String?) = Unit
                override fun engineGetBlockSize(): Int = delegate.blockSize
                override fun engineGetOutputSize(inputLen: Int): Int = delegate.getOutputSize(inputLen)
                override fun engineGetIV(): ByteArray? = when {
                    returnNullIv -> null
                    overrideIv != null -> overrideIv!!.copyOf()
                    else -> delegate.iv
                }
                override fun engineGetParameters(): AlgorithmParameters? = delegate.parameters

                override fun engineInit(opmode: Int, key: Key, random: SecureRandom?) {
                    if (opmode == Cipher.ENCRYPT_MODE) {
                        encryptInitWithoutParams++
                        if (generatedIvs.isNotEmpty()) {
                            val next = generatedIvs.removeFirst()
                            if (next == null) {
                                returnNullIv = true
                                overrideIv = null
                                delegate.init(opmode, key)
                            } else if (next.size == 12) {
                                returnNullIv = false
                                overrideIv = next.copyOf()
                                emittedIvs.add(next.copyOf())
                                delegate.init(opmode, key, GCMParameterSpec(128, next))
                            } else {
                                returnNullIv = false
                                overrideIv = next.copyOf()
                                delegate.init(opmode, key)
                            }
                            return
                        }
                    }
                    delegate.init(opmode, key, random)
                    if (opmode == Cipher.ENCRYPT_MODE) {
                        delegate.iv?.let { emittedIvs.add(it.copyOf()) }
                    }
                }

                override fun engineInit(
                    opmode: Int,
                    key: Key,
                    params: AlgorithmParameterSpec?,
                    random: SecureRandom?,
                ) {
                    if (opmode == Cipher.ENCRYPT_MODE && params != null) {
                        encryptInitWithParams++
                        throw InvalidAlgorithmParameterException("CALLER_NONCE_PROHIBITED")
                    }
                    if (opmode == Cipher.DECRYPT_MODE && params != null) {
                        decryptInitWithParams++
                    }
                    returnNullIv = false
                    overrideIv = null
                    delegate.init(opmode, key, params, random)
                }

                override fun engineInit(
                    opmode: Int,
                    key: Key,
                    params: AlgorithmParameters?,
                    random: SecureRandom?,
                ) {
                    if (opmode == Cipher.ENCRYPT_MODE && params != null) {
                        encryptInitWithParams++
                        throw InvalidAlgorithmParameterException("CALLER_NONCE_PROHIBITED")
                    }
                    delegate.init(opmode, key, params, random)
                }

                override fun engineUpdateAAD(src: ByteArray, offset: Int, len: Int) {
                    delegate.updateAAD(src, offset, len)
                }

                override fun engineUpdate(input: ByteArray, inputOffset: Int, inputLen: Int): ByteArray? =
                    delegate.update(input, inputOffset, inputLen)

                override fun engineUpdate(
                    input: ByteArray,
                    inputOffset: Int,
                    inputLen: Int,
                    output: ByteArray,
                    outputOffset: Int,
                ): Int = delegate.update(input, inputOffset, inputLen, output, outputOffset)

                override fun engineDoFinal(input: ByteArray?, inputOffset: Int, inputLen: Int): ByteArray =
                    if (input == null) delegate.doFinal() else delegate.doFinal(input, inputOffset, inputLen)

                override fun engineDoFinal(
                    input: ByteArray?,
                    inputOffset: Int,
                    inputLen: Int,
                    output: ByteArray,
                    outputOffset: Int,
                ): Int =
                    if (input == null) delegate.doFinal(output, outputOffset)
                    else delegate.doFinal(input, inputOffset, inputLen, output, outputOffset)
            }
            return object : Cipher(spi, provider, "AES/GCM/NoPadding") {}
        }
    }

    @Test fun saveOmitsCallerGcmParameterSpecWritesCipherIvAndRoundTrips() {
        val blobs = MemoryBlobs()
        val keys = MemoryKeys()
        val keyMint = RecordingKeyMintCipher()
        val store = EncryptedSessionStore(blobs, keys, { now }, keyMint::newCipher)
        val grant = makeGrant()
        val scope = scopeFor(grant)

        assertTrue(store.save(grant, scope))
        assertEquals(1, keyMint.encryptInitWithoutParams)
        assertEquals(0, keyMint.encryptInitWithParams)
        val firstBlob = blobs.bytes!!.copyOf()
        val firstHeader = firstBlob.copyOfRange(0, 6)
        assertArrayEquals(byteArrayOf('G'.code.toByte(), '2'.code.toByte(), 'C'.code.toByte(), 'S'.code.toByte(), 1, 12), firstHeader)
        val firstIv = firstBlob.copyOfRange(6, 18)
        assertArrayEquals(keyMint.emittedIvs[0], firstIv)

        assertTrue(store.save(grant, scope))
        assertEquals(2, keyMint.encryptInitWithoutParams)
        assertEquals(0, keyMint.encryptInitWithParams)
        val secondBlob = blobs.bytes!!.copyOf()
        val secondIv = secondBlob.copyOfRange(6, 18)
        assertArrayEquals(keyMint.emittedIvs[1], secondIv)
        assertFalse(firstIv.contentEquals(secondIv))
        assertFalse(firstBlob.contentEquals(secondBlob))

        val restoredWithKeyMint = store.restore(scope) as SessionRestoreResult.Restored
        assertEquals(1, keyMint.decryptInitWithParams)
        assertEquals(grant.token, restoredWithKeyMint.grant.token)
        assertEquals(grant.subject, restoredWithKeyMint.grant.subject)
        assertEquals(scope, restoredWithKeyMint.scope)

        val defaultStore = EncryptedSessionStore(blobs, keys, { now })
        val restoredWithJce = defaultStore.restore(scope) as SessionRestoreResult.Restored
        assertEquals(grant.token, restoredWithJce.grant.token)
    }

    @Test fun saveFailsClosedAndClearsWhenCipherReturnsInvalidOrNullIv() {
        val grant = makeGrant()
        val scope = scopeFor(grant)

        for (badIv in listOf(ByteArray(16) { 7 }, ByteArray(8) { 3 }, null)) {
            val blobs = MemoryBlobs()
            val keys = MemoryKeys()
            val validStore = EncryptedSessionStore(blobs, keys, { now })
            assertTrue(validStore.save(grant, scope))
            assertNotNull(blobs.bytes)
            assertEquals(0, keys.deleteCalls)

            val badCipher = RecordingKeyMintCipher(ArrayDeque<ByteArray?>().apply { addLast(badIv) })
            val badStore = EncryptedSessionStore(blobs, keys, { now }, badCipher::newCipher)
            assertFalse(badStore.save(grant, scope))
            assertEquals(1, badCipher.encryptInitWithoutParams)
            assertEquals(0, badCipher.encryptInitWithParams)
            assertNull(blobs.bytes)
            assertEquals(1, keys.deleteCalls)
            assertNull(keys.key)
        }
    }

    companion object {
        private fun generateKey(): SecretKey =
            KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
    }
}
