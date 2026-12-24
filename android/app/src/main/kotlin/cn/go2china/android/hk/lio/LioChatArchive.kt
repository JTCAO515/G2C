package cn.go2china.android.hk.lio

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.journey.field
import cn.go2china.android.journey.obj
import cn.go2china.android.journey.response
import cn.go2china.android.journey.text
import java.io.IOException
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.format.DateTimeParseException
import java.util.UUID

internal data class ArchiveEntry(
    val conversationId: String,
    val title: String?,
    val summary: String?,
    val updatedAt: String?,
    val messageCount: Int,
    val isOriginal: Boolean,
    val timelineVersion: Int,
    val reader: UUID,
) {
    init {
        cid(conversationId)
        require(messageCount in 0..1_000_000)
        require(timelineVersion in 1..4)
    }
}

internal data class ArchiveListPage(
    val entries: List<ArchiveEntry>,
    val nextCursor: String?,
)

internal data class ArchiveLocalDraft(
    val conversationId: String?,
    val text: String,
)

internal enum class ArchiveNotice {
    Expired,
    Refused,
    Offline,
    Invalid,
    Unavailable,
}

/** Monotonic fence tying every in-flight archive request to one account, thread, and generation. */
internal data class ArchiveTicket(
    val accountScope: String,
    val conversationId: String?,
    val requestGeneration: Long,
    val revision: UUID,
    val append: Boolean,
)

internal data class ResumeSelection(
    val conversationId: String?,
    val timelineVersion: Int,
    val cachedPage: LioPage?,
)

internal data class ArchiveUiState(
    val accountScope: String,
    val entries: List<ArchiveEntry> = emptyList(),
    val nextCursor: String? = null,
    val drafts: List<ArchiveLocalDraft> = emptyList(),
    val listLoading: Boolean = false,
    val listFailed: Boolean = false,
    val listNotice: ArchiveNotice? = null,
    val selectedEntry: ArchiveEntry? = null,
    val detailPage: LioPage? = null,
    val detailLoading: Boolean = false,
    val detailFailed: Boolean = false,
    val detailNotice: ArchiveNotice? = null,
    val activeConversationId: String? = null,
    val requestGeneration: Long = 0L,
    val sessionRevoked: Boolean = false,
)

internal interface LioArchiveSource {
    fun listConversations(cursor: String?, reader: UUID): ArchiveListPage
    fun readTimeline(conversationId: String, before: String?, version: Int): LioPage
    fun unsentDrafts(): List<ArchiveLocalDraft> = emptyList()
}

private fun sanitizeArchiveText(raw: String?, maxCodePoints: Int): String? {
    if (raw == null || raw.isBlank() || '\u0000' in raw) return null
    val trimmed = raw.trim()
    if (trimmed.codePointCount(0, trimmed.length) > maxCodePoints) return null
    if (trimmed.any {
            it.isISOControl() || Character.getType(it) == Character.FORMAT.toInt() ||
                it == '\u2028' || it == '\u2029'
        }
    ) return null
    return trimmed
}

private fun sanitizeArchiveTimestamp(raw: String?): String? {
    if (raw == null || raw.isBlank() || raw.length > 64) return null
    return try {
        when {
            raw.length == 10 -> LocalDate.parse(raw).toString()
            raw.endsWith("Z") -> Instant.parse(raw).toString()
            else -> OffsetDateTime.parse(raw).toInstant().toString()
        }
    } catch (_: DateTimeParseException) {
        null
    }
}

internal object LioArchiveWire {
    const val CONVERSATIONS_VERSION = "LIO-conversations.1"
    private val allowedItemFields = setOf(
        "conversation_id",
        "title",
        "summary",
        "updated_at",
        "message_count",
        "original",
        "timeline_version",
    )

    fun conversations(cursor: String? = null, limit: Int = 20): HkRequest {
        require(limit in 1..20)
        return HkRequest(
            "GET",
            query(
                "/v4/lio/conversations",
                "limit" to limit,
                "cursor" to cursor?.let { bounded(it, 2048) },
            ),
            maxResponseBytes = 1_000_000,
        )
    }

    fun decodeConversations(body: ByteArray, expectedCursor: String?, reader: UUID): ArchiveListPage {
        val root = response(body).only("version conversations next_cursor")
        require(root.text("version") == CONVERSATIONS_VERSION)
        val rows = root.rows("conversations", 20).map { item ->
            require(item.keySet().all { it in allowedItemFields })
            val conversationId = cid(item.text("conversation_id"))
            val count = item.numberAt("message_count", 0)
            require(count <= 1_000_000L)
            val title = if (item.has("title")) {
                item.optional("title")?.let { sanitizeArchiveText(it, 120) }
            } else null
            val summary = if (item.has("summary")) {
                item.optional("summary")?.let { sanitizeArchiveText(it, 160) }
            } else null
            val updatedAt = if (item.has("updated_at")) {
                item.optional("updated_at")?.let(::sanitizeArchiveTimestamp)
            } else null
            val isOriginal = if (item.has("original")) item.flag("original") else false
            val version = if (item.has("timeline_version")) {
                val parsed = item.numberAt("timeline_version", 1)
                require(parsed in 1..4)
                parsed.toInt()
            } else 4
            ArchiveEntry(
                conversationId = conversationId,
                title = title,
                summary = summary,
                updatedAt = updatedAt,
                messageCount = count.toInt(),
                isOriginal = isOriginal,
                timelineVersion = version,
                reader = reader,
            )
        }
        require(rows.distinctBy { it.conversationId }.size == rows.size)
        val nextCursor = root.optional("next_cursor")?.let {
            require(it != expectedCursor)
            bounded(it, 2048)
        }
        return ArchiveListPage(rows, nextCursor)
    }
}

internal class WireArchiveSource(
    private val client: HkClient,
    private val chat: LioChat,
    private val draftProvider: () -> List<ArchiveLocalDraft> = { emptyList() },
) : LioArchiveSource {
    override fun listConversations(cursor: String?, reader: UUID): ArchiveListPage {
        val reply = client.call(LioArchiveWire.conversations(cursor))
        if (reply.status != 200) throw HkFailure(reply.status)
        return LioArchiveWire.decodeConversations(reply.body, cursor, reader)
    }

    override fun readTimeline(conversationId: String, before: String?, version: Int): LioPage {
        return chat.page(cid(conversationId), before, version)
    }

    override fun unsentDrafts(): List<ArchiveLocalDraft> {
        client.current()
        return draftProvider().filter { it.text.isNotEmpty() }
    }
}

/**
 * Multi-session archive state controller with strict `(accountScope, conversationId, requestGeneration)`
 * fencing. Late responses from a previous account, closed session, previous conversation, or superseded
 * request are discarded without mutating state. Retryable failures preserve already loaded pages/cursors.
 */
internal class LioArchiveStore(
    private val client: HkClient,
    val source: LioArchiveSource,
    initialActiveConversationId: String? = null,
) {
    val accountScope: String = client.scope
    val revision: UUID = UUID.randomUUID()
    private val lock = Any()

    private var requestGeneration = 0L
    private var activeListGeneration = 0L
    private var activeDetailGeneration = 0L
    private var viewingConversationId: String? = null
    private var state = ArchiveUiState(
        accountScope = accountScope,
        activeConversationId = initialActiveConversationId?.let(::cid),
    )

    fun snapshot(): ArchiveUiState = synchronized(lock) { state }

    fun isCurrent(): Boolean = synchronized(lock) {
        !state.sessionRevoked && client.isCurrent()
    }

    fun setActiveConversation(conversationId: String?) = synchronized(lock) {
        if (state.sessionRevoked || !client.isCurrent()) return@synchronized
        state = state.copy(activeConversationId = conversationId?.let(::cid))
    }

    fun beginList(append: Boolean): Pair<ArchiveTicket, String?>? = synchronized(lock) {
        if (state.sessionRevoked || !client.isCurrent()) {
            revokeLocked()
            return null
        }
        val cursor = if (append) state.nextCursor ?: return null else null
        val generation = ++requestGeneration
        activeListGeneration = generation
        state = state.copy(
            listLoading = true,
            listFailed = false,
            listNotice = null,
            requestGeneration = generation,
        )
        ArchiveTicket(accountScope, null, generation, revision, append) to cursor
    }

    fun commitList(
        ticket: ArchiveTicket,
        page: ArchiveListPage,
        drafts: List<ArchiveLocalDraft>,
    ): Boolean = synchronized(lock) {
        if (!acceptsListLocked(ticket)) return false
        val combined = if (ticket.append) {
            val seen = state.entries.mapTo(mutableSetOf()) { it.conversationId }
            if (page.entries.any { it.conversationId in seen || it.reader != revision }) {
                state = state.copy(listLoading = false, listFailed = true, listNotice = ArchiveNotice.Invalid)
                return false
            }
            state.entries + page.entries
        } else {
            if (page.entries.any { it.reader != revision } ||
                page.entries.distinctBy { it.conversationId }.size != page.entries.size
            ) {
                state = state.copy(listLoading = false, listFailed = true, listNotice = ArchiveNotice.Invalid)
                return false
            }
            page.entries
        }
        val safeDrafts = drafts.filter { it.text.isNotEmpty() && it.conversationId != state.activeConversationId }
        state = state.copy(
            entries = combined,
            nextCursor = page.nextCursor,
            drafts = safeDrafts,
            listLoading = false,
            listFailed = false,
            listNotice = null,
        )
        true
    }

    fun failList(ticket: ArchiveTicket, notice: ArchiveNotice): Boolean = synchronized(lock) {
        if (!acceptsListLocked(ticket)) return false
        when (notice) {
            ArchiveNotice.Expired, ArchiveNotice.Refused -> {
                val cleared = state.copy(
                    entries = emptyList(),
                    nextCursor = null,
                    drafts = emptyList(),
                    selectedEntry = null,
                    detailPage = null,
                    listLoading = false,
                    listFailed = true,
                    listNotice = notice,
                    detailLoading = false,
                    detailFailed = false,
                    detailNotice = null,
                    sessionRevoked = notice == ArchiveNotice.Expired,
                )
                viewingConversationId = null
                activeDetailGeneration = ++requestGeneration
                state = cleared.copy(requestGeneration = activeDetailGeneration)
            }
            else -> {
                // Retain already loaded entries and cursor so retry replays the exact same page.
                state = state.copy(
                    listLoading = false,
                    listFailed = true,
                    listNotice = notice,
                )
            }
        }
        true
    }

    fun loadListSync(append: Boolean = false): Boolean {
        val (ticket, cursor) = beginList(append) ?: return false
        return try {
            val page = source.listConversations(cursor, revision)
            val drafts = if (append) snapshot().drafts else source.unsentDrafts()
            commitList(ticket, page, drafts)
        } catch (_: HkSessionLost) {
            failList(ticket, ArchiveNotice.Expired)
        } catch (failure: HkFailure) {
            failList(ticket, failure.toArchiveNotice())
        } catch (_: IOException) {
            failList(ticket, ArchiveNotice.Offline)
        } catch (_: IllegalArgumentException) {
            failList(ticket, ArchiveNotice.Invalid)
        }
    }

    fun beginDetail(entry: ArchiveEntry, earlier: Boolean): Pair<ArchiveTicket, String?>? = synchronized(lock) {
        if (state.sessionRevoked || !client.isCurrent()) {
            revokeLocked()
            return null
        }
        if (entry.reader != revision) return null
        val visible = state.entries.any { it.conversationId == entry.conversationId } ||
            (entry.isOriginal && state.activeConversationId != null)
        if (!visible) return null
        val existingPage = if (earlier) {
            state.detailPage?.takeIf { it.conversationId == entry.conversationId } ?: return null
        } else null
        val before = if (earlier) existingPage?.nextBefore ?: return null else null
        val generation = ++requestGeneration
        activeDetailGeneration = generation
        viewingConversationId = entry.conversationId
        state = state.copy(
            selectedEntry = entry,
            detailPage = if (earlier) existingPage else null,
            detailLoading = true,
            detailFailed = false,
            detailNotice = null,
            requestGeneration = generation,
        )
        ArchiveTicket(accountScope, entry.conversationId, generation, revision, earlier) to before
    }

    fun commitDetail(ticket: ArchiveTicket, page: LioPage): Boolean = synchronized(lock) {
        if (!acceptsDetailLocked(ticket)) return false
        if (page.session !== client || page.conversationId != ticket.conversationId) {
            state = state.copy(detailLoading = false, detailFailed = true, detailNotice = ArchiveNotice.Invalid)
            return false
        }
        val combined = if (ticket.append) {
            val existing = state.detailPage ?: return false
            if (existing.conversationId != ticket.conversationId || existing.session !== client) return false
            val seen = existing.messages.mapTo(mutableSetOf()) { it.messageId }
            if (page.messages.any { it.messageId in seen }) {
                state = state.copy(detailLoading = false, detailFailed = true, detailNotice = ArchiveNotice.Invalid)
                return false
            }
            LioPage(existing.conversationId, page.messages + existing.messages, page.nextBefore, client)
        } else {
            page
        }
        state = state.copy(
            detailPage = combined,
            detailLoading = false,
            detailFailed = false,
            detailNotice = null,
        )
        true
    }

    fun failDetail(ticket: ArchiveTicket, notice: ArchiveNotice): Boolean = synchronized(lock) {
        if (!acceptsDetailLocked(ticket)) return false
        when (notice) {
            ArchiveNotice.Expired, ArchiveNotice.Refused -> {
                state = state.copy(
                    detailPage = null,
                    detailLoading = false,
                    detailFailed = true,
                    detailNotice = notice,
                    sessionRevoked = notice == ArchiveNotice.Expired,
                )
            }
            else -> {
                // Retain the already loaded detail page and its nextBefore cursor on retryable failure.
                state = state.copy(
                    detailLoading = false,
                    detailFailed = true,
                    detailNotice = notice,
                )
            }
        }
        true
    }

    fun loadDetailSync(entry: ArchiveEntry, earlier: Boolean = false): Boolean {
        val (ticket, before) = beginDetail(entry, earlier) ?: return false
        return try {
            val page = source.readTimeline(entry.conversationId, before, entry.timelineVersion)
            commitDetail(ticket, page)
        } catch (_: HkSessionLost) {
            failDetail(ticket, ArchiveNotice.Expired)
        } catch (failure: HkFailure) {
            failDetail(ticket, failure.toArchiveNotice())
        } catch (_: IOException) {
            failDetail(ticket, ArchiveNotice.Offline)
        } catch (_: IllegalArgumentException) {
            failDetail(ticket, ArchiveNotice.Invalid)
        }
    }

    fun closeDetail() = synchronized(lock) {
        val generation = ++requestGeneration
        activeDetailGeneration = generation
        viewingConversationId = null
        state = state.copy(
            selectedEntry = null,
            detailPage = null,
            detailLoading = false,
            detailFailed = false,
            detailNotice = null,
            requestGeneration = generation,
        )
    }

    /** Restore and resume an existing conversation without creating a duplicate thread. */
    fun resume(entry: ArchiveEntry): ResumeSelection? = synchronized(lock) {
        if (state.sessionRevoked || !client.isCurrent()) {
            revokeLocked()
            return null
        }
        if (entry.reader != revision) return null
        val known = state.entries.any { it.conversationId == entry.conversationId } || entry.isOriginal
        if (!known) return null
        val generation = ++requestGeneration
        activeListGeneration = generation
        activeDetailGeneration = generation
        viewingConversationId = null
        val cached = state.detailPage?.takeIf {
            it.conversationId == entry.conversationId && it.session === client
        }
        val targetId = if (entry.isOriginal) null else entry.conversationId
        state = state.copy(
            activeConversationId = targetId,
            selectedEntry = null,
            detailPage = null,
            detailLoading = false,
            detailFailed = false,
            detailNotice = null,
            requestGeneration = generation,
        )
        ResumeSelection(targetId, entry.timelineVersion, cached)
    }

    /** Clear all cached lists, pages, drafts and invalidate any in-flight responses immediately. */
    fun clear(revoke: Boolean = true) = synchronized(lock) {
        val generation = ++requestGeneration
        activeListGeneration = generation
        activeDetailGeneration = generation
        viewingConversationId = null
        state = ArchiveUiState(
            accountScope = accountScope,
            requestGeneration = generation,
            sessionRevoked = revoke,
        )
    }

    private fun revokeLocked() {
        val generation = ++requestGeneration
        activeListGeneration = generation
        activeDetailGeneration = generation
        viewingConversationId = null
        state = ArchiveUiState(
            accountScope = accountScope,
            listNotice = ArchiveNotice.Expired,
            requestGeneration = generation,
            sessionRevoked = true,
        )
    }

    private fun acceptsListLocked(ticket: ArchiveTicket): Boolean =
        !state.sessionRevoked &&
            client.isCurrent() &&
            ticket.accountScope == accountScope &&
            ticket.revision == revision &&
            ticket.conversationId == null &&
            ticket.requestGeneration == activeListGeneration

    private fun acceptsDetailLocked(ticket: ArchiveTicket): Boolean =
        !state.sessionRevoked &&
            client.isCurrent() &&
            ticket.accountScope == accountScope &&
            ticket.revision == revision &&
            ticket.conversationId != null &&
            ticket.conversationId == viewingConversationId &&
            ticket.requestGeneration == activeDetailGeneration

    private fun HkFailure.toArchiveNotice(): ArchiveNotice = when (status) {
        401, 403 -> ArchiveNotice.Refused
        404 -> ArchiveNotice.Unavailable
        else -> ArchiveNotice.Offline
    }
}
