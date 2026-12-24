package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.journey.response
import cn.go2china.android.journey.text
import java.io.IOException
import java.util.UUID

/** Explicit legacy default chat only. A restored original never has POST authority. */
internal class LegacyLioMessage private constructor(
    private val client: HkClient,
    val original: LioSend,
    private val expectedChat: String?,
    private var canSubmit: Boolean,
) {
    sealed interface Result {
        class Accepted(val conversationId: String) : Result
        data object Unknown : Result
        data object Conflict : Result
        data object Quota : Result
        data object Refused : Result
    }

    private var result: Result = Result.Unknown

    companion object {
        fun prepare(client: HkClient, version: Int, text: String, language: String,
                    expectedChat: String? = null): LegacyLioMessage {
            require(version in 1..3)
            client.current()
            val original = LioSend.create(UUID.randomUUID().toString(), text, language, version)
            return LegacyLioMessage(client, original, expectedChat?.let(::cid), true)
        }

        // The consumer supplies the trusted owner of the saved original, never a new identity for it.
        fun recover(client: HkClient, ownerScope: String, original: LioSend,
                    expectedChat: String? = null): LegacyLioMessage {
            client.current()
            require(ownerScope == client.scope && original.version in 1..3)
            return LegacyLioMessage(client, original, expectedChat?.let(::cid), false)
        }
    }

    @Synchronized
    fun send(): Result {
        check(canSubmit)
        canSubmit = false
        result = exchange(post = true)
        return result
    }

    @Synchronized
    fun lookup(): Result {
        check(!canSubmit)
        client.current()
        // No v1 message lookup exists. A matching timeline row does not prove the input digest.
        if (original.version == 1 || result != Result.Unknown) return result
        result = exchange(post = false)
        return result
    }

    private fun exchange(post: Boolean): Result {
        val reply = try {
            client.call(if (post) original.post() else original.lookup())
        } catch (lost: HkSessionLost) {
            throw lost
        } catch (_: IOException) {
            return Result.Unknown
        }
        return when {
            reply.status == 200 -> {
                val chat = if (post) original.confirm(reply.body) else original.confirmLookup(reply.body)
                if (chat == null) return Result.Unknown
                require(expectedChat == null || expectedChat == chat)
                Result.Accepted(chat)
            }
            reply.status == 409 -> Result.Conflict
            post && reply.status in setOf(400, 401, 403, 413, 415, 429) -> {
                val quota = reply.status == 429
                val failure = response(reply.body).only("failure").text("failure")
                require(failure == if (quota) "quota" else "unavailable")
                if (quota) Result.Quota else Result.Refused
            }
            else -> Result.Unknown
        }
    }
}
