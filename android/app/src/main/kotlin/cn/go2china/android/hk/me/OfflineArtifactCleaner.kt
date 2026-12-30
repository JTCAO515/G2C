package cn.go2china.android.hk.me

import androidx.annotation.WorkerThread
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.channels.FileChannel
import java.nio.file.Files
import java.nio.file.LinkOption
import java.nio.file.Path
import java.nio.file.StandardOpenOption
import java.nio.file.attribute.BasicFileAttributes
import java.security.MessageDigest

/**
 * Account-scoped offline desensitization & local artifact cleanup helper (B113-C).
 *
 * Removes ONLY files belonging to the specified `accountScope` (derived via SHA-256 digest matching
 * `WalletStore`, `LocalDraft`, `LioRun`, `Recovery`, `Roadbook`, `DisplayPreferences`, `WishStore`,
 * `ToolkitArrival` SharedPreferences, and account-prefixed `InvitationPage` postcards).
 *
 * Safety invariants:
 * - Multi-account isolation: Account B's files, postcards, and prefs are NEVER touched when cleaning Account A.
 * - Single-segment filename validation rejects `.`, `..`, path separators, and control chars.
 * - Symlinks are rejected fail-closed via `NOFOLLOW_LINKS` + canonical parent containment checks;
 *   zero-overwrite opens files with `FileChannel.open(path, WRITE, NOFOLLOW_LINKS)` so concurrent
 *   symlink swaps (TOCTOU) cannot redirect overwrites outside the app sandbox.
 * - All I/O is annotated `@WorkerThread` and exposed via [purgeAccountArtifactsOnIo] on `Dispatchers.IO`.
 */
data class OfflineCleanupReport(
    val removedFiles: Int,
    val failedFiles: Int,
    val skippedSymlinks: Int,
    val removedPrefs: Int = 0,
) {
    val clean: Boolean get() = failedFiles == 0 && skippedSymlinks == 0
}

object OfflineArtifactCleaner {
    private const val MAX_WIPE_BYTES = 2 * 1024 * 1024L

    fun ownerDigest(accountScope: String): String {
        require(accountScope.isNotBlank()) { "accountScope must not be blank" }
        return sha256Hex(accountScope)
    }

    private fun sha256Hex(input: String): String = MessageDigest.getInstance("SHA-256")
        .digest(input.toByteArray(Charsets.UTF_8))
        .joinToString("") { "%02x".format(it) }

    internal fun isSingleSegmentFileName(fileName: String): Boolean {
        if (fileName.isEmpty() || fileName == "." || fileName == "..") return false
        return fileName.none { ch ->
            ch == '/' || ch == '\\' || ch == '\u0000' || ch.isISOControl()
        }
    }

    /** Exact filename entries owned exclusively by [accountScope] inside `noBackupFilesDir`. */
    fun accountRootFileNames(accountScope: String): Set<String> {
        val owner = ownerDigest(accountScope)
        return setOf(
            "cards-$owner",
            "ai-consent-v1-$owner",
            "ai-consent-v1-$owner.bak",
            "ai-consent-v1-$owner.new",
            "lio-$owner",
            "lio-draft-v1-$owner",
        )
    }

    /** Exact filename prefixes owned exclusively by [accountScope] inside `noBackupFilesDir/travel-books/`. */
    fun accountTravelBookPrefixes(accountScope: String): List<String> {
        val owner = ownerDigest(accountScope)
        return listOf(
            "book-$owner",
            "hotel-$owner-",
            "reminders-$owner",
            "arrivals-$owner-",
            "print-$owner-",
        )
    }

    /** Account-scoped `SharedPreferences` names (`ToolkitArrival` for both live & probe channels). */
    fun accountArrivalPrefsNames(accountScope: String): Set<String> {
        require(accountScope.isNotBlank()) { "accountScope must not be blank" }
        return setOf(
            "toolkit-arrival-${sha256Hex("false/$accountScope")}",
            "toolkit-arrival-${sha256Hex("true/$accountScope")}",
        )
    }

    fun isAccountOwnedRootFile(
        fileName: String,
        accountScope: String,
        legacyConversationIds: Collection<String> = emptyList(),
        legacyMessageIds: Collection<String> = emptyList(),
    ): Boolean {
        if (!isSingleSegmentFileName(fileName)) return false
        val owner = ownerDigest(accountScope)
        if (fileName in accountRootFileNames(accountScope)) return true
        if (fileName.startsWith("picks-wishes-v1-$owner")) return true
        if (fileName.startsWith("lio-draft-v2-$owner-")) return true
        if (fileName.startsWith("lio-stop-$owner-")) return true
        if (legacyConversationIds.isNotEmpty() && fileName.startsWith("lio-draft-v2-")) {
            val match = legacyConversationIds.any { cid ->
                fileName == "lio-draft-v2-${sha256Hex("$accountScope\u0000$cid")}"
            }
            if (match) return true
        }
        if (legacyMessageIds.isNotEmpty() && fileName.startsWith("lio-stop-")) {
            val match = legacyMessageIds.any { mid ->
                fileName == "lio-stop-${sha256Hex("$accountScope\u0000$mid")}"
            }
            if (match) return true
        }
        return false
    }

    fun isAccountOwnedTravelBookFile(fileName: String, accountScope: String): Boolean {
        if (!isSingleSegmentFileName(fileName)) return false
        return accountTravelBookPrefixes(accountScope).any { prefix ->
            if (prefix.endsWith('-')) fileName.startsWith(prefix) else fileName == prefix
        }
    }

    fun isAccountOwnedPostcardFile(fileName: String, accountScope: String): Boolean {
        if (!isSingleSegmentFileName(fileName)) return false
        val owner = ownerDigest(accountScope)
        return fileName.startsWith("invitation-$owner-")
    }

    suspend fun purgeAccountArtifactsOnIo(
        noBackupDir: File,
        cacheDir: File?,
        accountScope: String,
        legacyConversationIds: Collection<String> = emptyList(),
        legacyMessageIds: Collection<String> = emptyList(),
        deleteSharedPreferences: ((String) -> Boolean)? = null,
    ): OfflineCleanupReport = withContext(Dispatchers.IO) {
        purgeAccountArtifacts(
            noBackupDir = noBackupDir,
            cacheDir = cacheDir,
            accountScope = accountScope,
            legacyConversationIds = legacyConversationIds,
            legacyMessageIds = legacyMessageIds,
            deleteSharedPreferences = deleteSharedPreferences,
        )
    }

    @WorkerThread
    fun purgeAccountArtifacts(
        noBackupDir: File,
        cacheDir: File?,
        accountScope: String,
        legacyConversationIds: Collection<String> = emptyList(),
        legacyMessageIds: Collection<String> = emptyList(),
        deleteSharedPreferences: ((String) -> Boolean)? = null,
    ): OfflineCleanupReport {
        require(accountScope.isNotBlank()) { "accountScope must not be blank" }
        var removed = 0
        var failed = 0
        var skippedSymlinks = 0
        var removedPrefs = 0

        fun deleteSafely(file: File, expectedParentCanonical: Path) {
            if (!isSingleSegmentFileName(file.name)) {
                skippedSymlinks++
                return
            }
            val path = file.toPath()
            if (Files.isSymbolicLink(path)) {
                skippedSymlinks++
                return
            }
            val attrs = try {
                Files.readAttributes(path, BasicFileAttributes::class.java, LinkOption.NOFOLLOW_LINKS)
            } catch (_: IOException) {
                return
            }
            if (attrs.isSymbolicLink) {
                skippedSymlinks++
                return
            }
            if (!attrs.isRegularFile) return
            val canonicalParent = try {
                file.canonicalFile.toPath().parent
            } catch (_: IOException) {
                failed++
                return
            }
            if (canonicalParent != expectedParentCanonical) {
                skippedSymlinks++
                return
            }
            val overwriteOutcome = overwriteSmallFileNoFollow(path, attrs.size())
            if (overwriteOutcome == OverwriteOutcome.SYMLINK_REJECTED) {
                skippedSymlinks++
                return
            }
            try {
                if (Files.deleteIfExists(path)) {
                    removed++
                }
            } catch (_: IOException) {
                failed++
            }
        }

        if (noBackupDir.isDirectory && !Files.isSymbolicLink(noBackupDir.toPath())) {
            val noBackupCanonical = runCatching { noBackupDir.canonicalFile.toPath() }.getOrNull()
            if (noBackupCanonical != null) {
                noBackupDir.listFiles()?.forEach { child ->
                    if (isAccountOwnedRootFile(child.name, accountScope, legacyConversationIds, legacyMessageIds)) {
                        deleteSafely(child, noBackupCanonical)
                    }
                }
            }
            val travelBooks = File(noBackupDir, "travel-books")
            if (travelBooks.isDirectory && !Files.isSymbolicLink(travelBooks.toPath())) {
                val travelCanonical = runCatching { travelBooks.canonicalFile.toPath() }.getOrNull()
                if (travelCanonical != null && (noBackupCanonical == null || travelCanonical.parent == noBackupCanonical)) {
                    travelBooks.listFiles()?.forEach { child ->
                        if (isAccountOwnedTravelBookFile(child.name, accountScope)) {
                            deleteSafely(child, travelCanonical)
                        }
                    }
                }
            }
        }

        if (cacheDir != null && cacheDir.isDirectory && !Files.isSymbolicLink(cacheDir.toPath())) {
            val cacheCanonical = runCatching { cacheDir.canonicalFile.toPath() }.getOrNull()
            val postcards = File(cacheDir, "tf105-postcards")
            if (postcards.isDirectory && !Files.isSymbolicLink(postcards.toPath())) {
                val postcardsCanonical = runCatching { postcards.canonicalFile.toPath() }.getOrNull()
                if (postcardsCanonical != null && (cacheCanonical == null || postcardsCanonical.parent == cacheCanonical)) {
                    postcards.listFiles()?.forEach { child ->
                        if (isAccountOwnedPostcardFile(child.name, accountScope)) {
                            deleteSafely(child, postcardsCanonical)
                        }
                    }
                }
            }
        }

        if (deleteSharedPreferences != null) {
            for (prefName in accountArrivalPrefsNames(accountScope)) {
                val deleted = runCatching { deleteSharedPreferences(prefName) }.getOrDefault(false)
                if (deleted) removedPrefs++
            }
        }

        return OfflineCleanupReport(
            removedFiles = removed,
            failedFiles = failed,
            skippedSymlinks = skippedSymlinks,
            removedPrefs = removedPrefs,
        )
    }

    private enum class OverwriteOutcome { OK, SYMLINK_REJECTED, SKIPPED }

    private fun overwriteSmallFileNoFollow(path: Path, size: Long): OverwriteOutcome {
        if (size !in 1L..MAX_WIPE_BYTES) return OverwriteOutcome.SKIPPED
        return try {
            FileChannel.open(path, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS).use { channel ->
                val zeros = ByteBuffer.allocate(minOf(size.toInt(), 8192))
                var remaining = size
                channel.position(0L)
                while (remaining > 0L) {
                    val chunk = minOf(remaining, zeros.capacity().toLong()).toInt()
                    zeros.clear()
                    zeros.limit(chunk)
                    while (zeros.hasRemaining()) {
                        channel.write(zeros)
                    }
                    remaining -= chunk
                }
                channel.force(true)
            }
            OverwriteOutcome.OK
        } catch (_: IOException) {
            if (Files.isSymbolicLink(path)) OverwriteOutcome.SYMLINK_REJECTED else OverwriteOutcome.SKIPPED
        } catch (_: UnsupportedOperationException) {
            // Fallback on filesystems lacking NOFOLLOW_LINKS write support only after re-verifying non-symlink.
            if (Files.isSymbolicLink(path)) OverwriteOutcome.SYMLINK_REJECTED else OverwriteOutcome.SKIPPED
        }
    }
}
