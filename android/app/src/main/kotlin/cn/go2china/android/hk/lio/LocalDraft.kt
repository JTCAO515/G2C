package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.HkClient
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.nio.file.Files
import java.nio.file.LinkOption
import java.nio.file.StandardCopyOption
import java.security.GeneralSecurityException
import java.security.ProviderException
import javax.crypto.Cipher
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal const val DRAFT_DELAY_MS = 300L
private const val MAX_DRAFT = 1_048_576
private const val IV_BYTES = 12
private const val TAG_BYTES = 16

/** Encrypted per-account draft. Null `conversationId` targets the default single chat (`lio-draft-v1-`). */
internal class LocalDraft private constructor(
    private val client: HkClient,
    private val directory: File,
    conversationId: String?,
    private val key: (alias: String, create: Boolean) -> SecretKey,
) {
    constructor(
        client: HkClient,
        directory: File,
        key: (alias: String, create: Boolean) -> SecretKey,
    ) : this(client, directory, null, key)

    companion object {
        fun forConversation(
            client: HkClient,
            directory: File,
            conversationId: String?,
            key: (alias: String, create: Boolean) -> SecretKey,
        ): LocalDraft = LocalDraft(client, directory, conversationId, key)
    }

    private val name = if (conversationId == null) {
        "lio-draft-v1-" + digest(client.scope.toByteArray())
    } else {
        "lio-draft-v2-" + digest(client.scope.toByteArray()) + "-" + digest(cid(conversationId).toByteArray())
    }
    private val record = File(directory, name)
    private var pending: String? = null
    private var revision = 0L

    private fun checkRecord(): Boolean {
        val path = record.toPath()
        if (Files.notExists(path, LinkOption.NOFOLLOW_LINKS)) return false
        if (!Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS) ||
            record.length() !in (IV_BYTES + TAG_BYTES + 1L)..(MAX_DRAFT + IV_BYTES + TAG_BYTES).toLong()) {
            throw IOException("Invalid draft file")
        }
        return true
    }

    private inline fun <T> protectedStorage(operation: () -> T): T {
        client.current()
        return try {
            operation().also { client.current() }
        } catch (e: GeneralSecurityException) {
            throw IOException("Draft protection unavailable", e)
        } catch (e: ProviderException) {
            throw IOException("Draft key unavailable", e)
        } catch (e: SecurityException) {
            throw IOException("Draft storage unavailable", e)
        }
    }

    fun restore(): String = protectedStorage {
        if (!checkRecord()) return@protectedStorage ""
        val bytes = record.readBytes()
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(name, false), GCMParameterSpec(128, bytes, 0, IV_BYTES))
        cipher.updateAAD(name.toByteArray())
        cipher.doFinal(bytes, IV_BYTES, bytes.size - IV_BYTES).decodeToString(throwOnInvalidSequence = true)
    }

    // Serialized with the lifecycle flush. A cancelled debounce cannot overwrite the next edit.
    @Synchronized fun edit(value: String): Long {
        pending = value
        return ++revision
    }

    @Synchronized fun flush(expected: Long? = null) {
        if (expected != null && revision != expected) return
        val value = pending ?: return
        protectedStorage {
            val exists = checkRecord()
            if (value.isEmpty()) {
                if (exists) Files.delete(record.toPath())
            } else {
                val bytes = value.encodeToByteArray(throwOnInvalidSequence = true)
                if (bytes.size > MAX_DRAFT) throw IOException("Draft too large")
                val cipher = Cipher.getInstance("AES/GCM/NoPadding")
                cipher.init(Cipher.ENCRYPT_MODE, key(name, !exists))
                cipher.updateAAD(name.toByteArray())
                if (cipher.iv.size != IV_BYTES) throw IOException("Invalid draft nonce")
                val sealed = cipher.doFinal(bytes)
                val tmp = File.createTempFile("lio-", ".encrypted", directory)
                try {
                    FileOutputStream(tmp).use {
                        it.write(cipher.iv)
                        it.write(sealed)
                        it.fd.sync()
                    }
                    client.current()
                    Files.move(tmp.toPath(), record.toPath(), StandardCopyOption.ATOMIC_MOVE,
                        StandardCopyOption.REPLACE_EXISTING)
                } finally {
                    Files.deleteIfExists(tmp.toPath())
                }
            }
        }
        pending = null
    }
}
