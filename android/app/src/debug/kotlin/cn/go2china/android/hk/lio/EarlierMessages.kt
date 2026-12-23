package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.hk.lio.LioChat.Notice
import java.io.IOException

/** A read is valid only at the exact page boundary that requested it, even after a same-account login. */
internal class EarlierMessages(private val client: HkClient, private val source: LioPage) {
    private val cursor = requireNotNull(source.nextBefore)
    private val conversation = requireNotNull(source.conversationId)

    fun appliesTo(current: LioPage?): Boolean =
        current === source && source.session === client && client.isCurrent() && !source.submitted.get() &&
            source.messages.firstOrNull()?.messageId == cursor

    class Result(val page: LioPage?, val notice: Notice, val firstInserted: String? = null, val retry: Boolean = false)

    fun read(service: LioChat): Result {
        if (!appliesTo(source)) return Result(null, Notice.Expired)
        return try {
            val earlier = service.page(conversation, cursor)
            if (earlier.session !== client) return Result(null, Notice.Expired)
            // The wire already excludes the cursor and duplicates within one page. Check across pages too.
            val known = source.messages.mapTo(mutableSetOf()) { it.messageId }
            require(earlier.messages.none { it.messageId in known })
            val combined = LioPage(conversation, earlier.messages + source.messages, earlier.nextBefore, client)
            Result(combined, Notice.Ready, earlier.messages.firstOrNull()?.messageId)
        } catch (_: HkSessionLost) {
            Result(null, Notice.Expired)
        } catch (failure: HkFailure) {
            if (failure.status == 401 || failure.status == 403) Result(null, Notice.Refused)
            else unavailable()
        } catch (_: IOException) {
            unavailable()
        } catch (_: IllegalArgumentException) {
            unavailable()
        }
    }

    private fun unavailable() = Result(source, Notice.Ready, retry = true)
}
