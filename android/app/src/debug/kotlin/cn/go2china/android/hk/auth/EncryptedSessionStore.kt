package cn.go2china.android.hk.auth

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import cn.go2china.android.journey.response
import cn.go2china.android.journey.text
import com.google.gson.JsonObject
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.nio.file.AtomicMoveNotSupportedException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.GeneralSecurityException
import java.security.KeyStore
import java.security.ProviderException
import java.time.Instant
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal const val SESSION_KEY_ALIAS = "cn.go2china.android.hk.session.1"
internal const val ENVELOPE_FORMAT_VERSION = 1
private val ENVELOPE_MAGIC = byteArrayOf('G'.code.toByte(), '2'.code.toByte(), 'C'.code.toByte(), 'S'.code.toByte())
private const val GCM_IV_BYTES = 12
private const val GCM_TAG_BITS = 128
private const val HEADER_BYTES = 6 // 4 magic + 1 format version + 1 iv length
private const val MAX_BLOB_BYTES = 16 * 1024

internal data class PersistedGrantEnvelope(
    val formatVersion: Int,
    val version: String,
    val subject: String,
    val accessToken: String,
    val expiresEpochSecond: Long,
    val issuedEpochSecond: Long,
    val scope: String,
    val savedAtEpochSecond: Long,
) {
    override fun toString(): String = "PersistedGrantEnvelope(redacted)"
}

internal sealed interface SessionRestoreResult {
    data object Empty : SessionRestoreResult
    class Restored(val grant: Grant, val scope: String) : SessionRestoreResult
    enum class FailureReason {
        CORRUPT_ENVELOPE,
        VERSION_MISMATCH,
        KEY_UNAVAILABLE,
        DECRYPT_FAILED,
        SCOPE_MISMATCH,
        EXPIRED,
        INVALID_GRANT,
        STORAGE_ERROR,
    }
    class Failed(val reason: FailureReason) : SessionRestoreResult
}

internal interface SessionCipherKeyProvider {
    fun getOrCreateKey(): SecretKey
    /** Must return null rather than creating a new key during restore. */
    fun getExistingKey(): SecretKey?
    fun deleteKey()
}

internal interface AtomicBlobStore {
    fun read(): ByteArray?
    fun writeAtomically(bytes: ByteArray)
    fun clear()
}

internal object SessionEnvelopeCodec {
    private val allowedKeys = setOf(
        "format_version", "version", "subject", "access_token",
        "expires_epoch_second", "issued_epoch_second", "scope", "saved_at_epoch_second",
    )

    fun encode(envelope: PersistedGrantEnvelope): ByteArray {
        val json = JsonObject().apply {
            addProperty("format_version", envelope.formatVersion)
            addProperty("version", envelope.version)
            addProperty("subject", envelope.subject)
            addProperty("access_token", envelope.accessToken)
            addProperty("expires_epoch_second", envelope.expiresEpochSecond)
            addProperty("issued_epoch_second", envelope.issuedEpochSecond)
            addProperty("scope", envelope.scope)
            addProperty("saved_at_epoch_second", envelope.savedAtEpochSecond)
        }
        return json.toString().toByteArray(Charsets.UTF_8)
    }

    fun decode(bytes: ByteArray): Result<PersistedGrantEnvelope> = try {
        val obj = response(bytes)
        require(obj.keySet() == allowedKeys)
        val formatVersion = obj.exactLong("format_version")
        val version = obj.text("version")
        val subject = obj.text("subject")
        val accessToken = obj.text("access_token")
        val expiresEpochSecond = obj.exactLong("expires_epoch_second")
        val issuedEpochSecond = obj.exactLong("issued_epoch_second")
        val scope = obj.text("scope")
        val savedAtEpochSecond = obj.exactLong("saved_at_epoch_second")
        require(formatVersion in Int.MIN_VALUE..Int.MAX_VALUE)
        require(version in setOf(INVITE_VERSION, FORMAL_VERSION))
        require(subject.matches(Regex("m4-synthetic-demo-[a-z0-9]{12}")))
        require(accessToken.length <= 4096 && accessToken.matches(jwtShape))
        require(scope.matches(Regex("[0-9a-f]{64}")))
        require(expiresEpochSecond > 0 && issuedEpochSecond > 0 && savedAtEpochSecond > 0)
        Result.success(
            PersistedGrantEnvelope(
                formatVersion = formatVersion.toInt(),
                version = version,
                subject = subject,
                accessToken = accessToken,
                expiresEpochSecond = expiresEpochSecond,
                issuedEpochSecond = issuedEpochSecond,
                scope = scope,
                savedAtEpochSecond = savedAtEpochSecond,
            ),
        )
    } catch (_: IllegalArgumentException) {
        Result.failure(IllegalArgumentException("Invalid envelope"))
    }

    private fun JsonObject.exactLong(key: String): Long {
        val el = get(key) ?: throw IllegalArgumentException("Missing $key")
        require(el.isJsonPrimitive && el.asJsonPrimitive.isNumber)
        return el.asString.toLong()
    }
}

internal class AndroidKeyStoreSessionKeyProvider(
    private val alias: String = SESSION_KEY_ALIAS,
) : SessionCipherKeyProvider {
    @Synchronized
    override fun getOrCreateKey(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        if (store.containsAlias(alias)) {
            return (store.getKey(alias, null) as? SecretKey) ?: throw GeneralSecurityException("Key missing")
        }
        val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .setRandomizedEncryptionRequired(true)
            .build()
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
            .apply { init(spec) }
            .generateKey()
    }

    @Synchronized
    override fun getExistingKey(): SecretKey? {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        if (!store.containsAlias(alias)) return null
        return store.getKey(alias, null) as? SecretKey
    }

    @Synchronized
    override fun deleteKey() {
        try {
            val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            if (store.containsAlias(alias)) store.deleteEntry(alias)
        } catch (_: GeneralSecurityException) {
            // Best-effort cleanup. Blob deletion still guarantees fail-closed behavior.
        } catch (_: ProviderException) {
            // Same as above.
        } catch (_: IOException) {
            // Same as above.
        }
    }
}

internal class FileAtomicBlobStore(private val target: File) : AtomicBlobStore {
    private val temp get() = File(target.parentFile, "${target.name}.tmp")

    @Synchronized
    override fun read(): ByteArray? {
        if (!target.exists()) return null
        if (!target.isFile || target.length() !in 1L..MAX_BLOB_BYTES.toLong()) {
            clear()
            throw IOException("Unexpected session blob size")
        }
        return target.readBytes()
    }

    @Synchronized
    override fun writeAtomically(bytes: ByteArray) {
        require(bytes.size in 1..MAX_BLOB_BYTES)
        val parent = target.parentFile ?: throw IOException("Missing session directory")
        if (!parent.exists() && !parent.mkdirs()) throw IOException("Unable to create session directory")
        val tmp = temp
        try {
            FileOutputStream(tmp).use { out ->
                out.write(bytes)
                out.fd.sync()
            }
            try {
                Files.move(
                    tmp.toPath(),
                    target.toPath(),
                    StandardCopyOption.ATOMIC_MOVE,
                    StandardCopyOption.REPLACE_EXISTING,
                )
            } catch (_: AtomicMoveNotSupportedException) {
                try {
                    Files.move(
                        tmp.toPath(),
                        target.toPath(),
                        StandardCopyOption.REPLACE_EXISTING,
                    )
                } catch (_: IOException) {
                    if (!tmp.renameTo(target)) {
                        if (target.exists() && !target.delete()) throw IOException("Unable to replace session file")
                        if (!tmp.renameTo(target)) throw IOException("Unable to move session file into place")
                    }
                }
            }
        } catch (error: IOException) {
            tmp.delete()
            throw error
        }
    }

    @Synchronized
    override fun clear() {
        val tmp = temp
        if (tmp.exists()) tmp.delete()
        if (target.exists()) target.delete()
    }
}

/**
 * Fail-closed AES-256-GCM encrypted session credential store.
 * - Never writes plaintext to disk under any failure.
 * - Never creates a Keystore key during restore.
 * - Atomically erases stored ciphertext on sign-out, expiry, mismatch, corruption or decryption failure.
 */
internal class EncryptedSessionStore(
    private val blobs: AtomicBlobStore,
    private val keys: SessionCipherKeyProvider,
    private val now: () -> Instant = Instant::now,
    private val cipherFactory: () -> Cipher = { Cipher.getInstance("AES/GCM/NoPadding") },
) {
    @Synchronized
    fun save(grant: Grant, scope: String): Boolean {
        val expectedScope = authSha256("hk/${grant.version}/${grant.subject}")
        val timestamp = now()
        if (scope != expectedScope || grant.expires <= timestamp || grant.version !in setOf(INVITE_VERSION, FORMAL_VERSION)) {
            clear()
            return false
        }
        val envelope = PersistedGrantEnvelope(
            formatVersion = ENVELOPE_FORMAT_VERSION,
            version = grant.version,
            subject = grant.subject,
            accessToken = grant.token,
            expiresEpochSecond = grant.expires.epochSecond,
            issuedEpochSecond = grant.issued,
            scope = scope,
            savedAtEpochSecond = timestamp.epochSecond,
        )
        var plaintext: ByteArray? = null
        return try {
            val key = keys.getOrCreateKey()
            val cipher = cipherFactory()
            cipher.init(Cipher.ENCRYPT_MODE, key)
            val iv = cipher.iv?.copyOf()
            if (iv == null || iv.size != GCM_IV_BYTES) {
                throw GeneralSecurityException("Unexpected GCM IV length")
            }
            val header = byteArrayOf(
                ENVELOPE_MAGIC[0], ENVELOPE_MAGIC[1], ENVELOPE_MAGIC[2], ENVELOPE_MAGIC[3],
                ENVELOPE_FORMAT_VERSION.toByte(),
                iv.size.toByte(),
            )
            plaintext = SessionEnvelopeCodec.encode(envelope)
            cipher.updateAAD(header)
            val ciphertext = cipher.doFinal(plaintext)
            val blob = ByteArray(header.size + iv.size + ciphertext.size)
            System.arraycopy(header, 0, blob, 0, header.size)
            System.arraycopy(iv, 0, blob, header.size, iv.size)
            System.arraycopy(ciphertext, 0, blob, header.size + iv.size, ciphertext.size)
            blobs.writeAtomically(blob)
            true
        } catch (_: GeneralSecurityException) {
            clear()
            false
        } catch (_: ProviderException) {
            clear()
            false
        } catch (_: IOException) {
            clear()
            false
        } catch (_: IllegalArgumentException) {
            clear()
            false
        } finally {
            plaintext?.fill(0)
        }
    }

    @Synchronized
    fun restore(expectedScope: String? = null): SessionRestoreResult {
        val blob = try {
            blobs.read()
        } catch (_: IOException) {
            clearQuietly()
            return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.STORAGE_ERROR)
        }
        if (blob == null) return SessionRestoreResult.Empty
        if (blob.size <= HEADER_BYTES + GCM_IV_BYTES + (GCM_TAG_BITS / 8) || blob.size > MAX_BLOB_BYTES) {
            clearQuietly()
            return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.CORRUPT_ENVELOPE)
        }
        if (blob[0] != ENVELOPE_MAGIC[0] || blob[1] != ENVELOPE_MAGIC[1] ||
            blob[2] != ENVELOPE_MAGIC[2] || blob[3] != ENVELOPE_MAGIC[3]
        ) {
            clearQuietly()
            return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.CORRUPT_ENVELOPE)
        }
        val headerFormatVersion = blob[4].toInt() and 0xff
        if (headerFormatVersion != ENVELOPE_FORMAT_VERSION) {
            clearQuietly()
            return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.VERSION_MISMATCH)
        }
        val ivLen = blob[5].toInt() and 0xff
        if (ivLen != GCM_IV_BYTES) {
            clearQuietly()
            return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.CORRUPT_ENVELOPE)
        }
        val key = try {
            keys.getExistingKey()
        } catch (_: GeneralSecurityException) {
            clearQuietly()
            return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.KEY_UNAVAILABLE)
        } catch (_: ProviderException) {
            clearQuietly()
            return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.KEY_UNAVAILABLE)
        } catch (_: IOException) {
            clearQuietly()
            return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.KEY_UNAVAILABLE)
        }
        if (key == null) {
            clearQuietly()
            return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.KEY_UNAVAILABLE)
        }
        var plaintext: ByteArray? = null
        return try {
            val header = blob.copyOfRange(0, HEADER_BYTES)
            val iv = blob.copyOfRange(HEADER_BYTES, HEADER_BYTES + ivLen)
            val ciphertext = blob.copyOfRange(HEADER_BYTES + ivLen, blob.size)
            val cipher = cipherFactory()
            cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(GCM_TAG_BITS, iv))
            cipher.updateAAD(header)
            plaintext = cipher.doFinal(ciphertext)
            val envelope = SessionEnvelopeCodec.decode(plaintext).getOrElse {
                clearQuietly()
                return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.CORRUPT_ENVELOPE)
            }
            if (envelope.formatVersion != ENVELOPE_FORMAT_VERSION) {
                clearQuietly()
                return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.VERSION_MISMATCH)
            }
            val derivedScope = authSha256("hk/${envelope.version}/${envelope.subject}")
            if (envelope.scope != derivedScope || (expectedScope != null && envelope.scope != expectedScope)) {
                clearQuietly()
                return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.SCOPE_MISMATCH)
            }
            val current = now()
            val expires = Instant.ofEpochSecond(envelope.expiresEpochSecond)
            if (expires <= current) {
                clearQuietly()
                return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.EXPIRED)
            }
            val grantJson = JsonObject().apply {
                addProperty("version", envelope.version)
                addProperty("access_token", envelope.accessToken)
                addProperty("subject", envelope.subject)
                addProperty("expires_at", expires.toString())
            }
            val validated = try {
                grantJson.grant(current, envelope.version)
            } catch (_: IllegalArgumentException) {
                clearQuietly()
                return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.INVALID_GRANT)
            }
            if (validated.issued != envelope.issuedEpochSecond || validated.expires.epochSecond != envelope.expiresEpochSecond) {
                clearQuietly()
                return SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.INVALID_GRANT)
            }
            SessionRestoreResult.Restored(validated, derivedScope)
        } catch (_: GeneralSecurityException) {
            clearQuietly()
            SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.DECRYPT_FAILED)
        } catch (_: ProviderException) {
            clearQuietly()
            SessionRestoreResult.Failed(SessionRestoreResult.FailureReason.DECRYPT_FAILED)
        } finally {
            plaintext?.fill(0)
        }
    }

    @Synchronized
    fun clear() {
        try {
            blobs.clear()
        } finally {
            try {
                keys.deleteKey()
            } catch (_: Exception) {
                // Best-effort cryptographic erasure; ciphertext deletion remains authoritative.
            }
        }
    }

    private fun clearQuietly() {
        try {
            clear()
        } catch (_: IOException) {
            // Best-effort fail-closed erase; never fall back to plaintext or return stale grant.
        }
    }

    companion object {
        fun forApp(noBackupFilesDir: File, now: () -> Instant = Instant::now): EncryptedSessionStore =
            EncryptedSessionStore(
                blobs = FileAtomicBlobStore(File(noBackupFilesDir, "session/session.enc")),
                keys = AndroidKeyStoreSessionKeyProvider(),
                now = now,
            )
    }
}
