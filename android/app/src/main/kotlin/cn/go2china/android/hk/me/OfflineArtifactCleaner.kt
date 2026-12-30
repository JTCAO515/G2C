package cn.go2china.android.hk.me

import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import java.nio.file.Files
import java.security.MessageDigest

/**
 * Account-scoped offline desensitization & local artifact cleanup helper (B113-C).
 *
 * Removes ONLY files belonging to the specified `accountScope` (derived via SHA-256 digest matching
 * `WalletStore`, `LocalDraft`, `Recovery`, `Roadbook`, `DisplayPreferences`, and `WishStore`), plus
 * ephemeral share cache files (`tf105-postcards/`).
 *
 * Safety invariants:
 * - Multi-account isolation: Account B's files are NEVER touched when cleaning Account A.
 * - Symlinks are rejected fail-closed (never followed).
 * - Sensitive regular files <= 2 MiB are zero-overwritten before deletion to prevent plaintext recovery.
 */
data class OfflineCleanupReport(
    val removedFiles: Int,
    val failedFiles: Int,
    val skippedSymlinks: Int,
) {
    val clean: Boolean get() = failedFiles == 0 && skippedSymlinks == 0
}

object OfflineArtifactCleaner {
    private const val MAX_WIPE_BYTES = 2 * 1024 * 1024L

    fun ownerDigest(accountScope: String): String {
        require(accountScope.isNotBlank()) { "accountScope must not be blank" }
        return MessageDigest.getInstance("SHA-256")
            .digest(accountScope.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
    }

    /** Exact filename prefixes owned exclusively by [accountScope] inside `noBackupFilesDir`. */
    fun accountRootFileNames(accountScope: String): Set<String> {
        val owner = ownerDigest(accountScope)
        return setOf(
            "cards-$owner",
            "ai-consent-v1-$owner",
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

    fun isAccountOwnedRootFile(fileName: String, accountScope: String): Boolean {
        val owner = ownerDigest(accountScope)
        if (fileName in accountRootFileNames(accountScope)) return true
        if (fileName.startsWith("picks-wishes-v1-$owner")) return true
        return false
    }

    fun isAccountOwnedTravelBookFile(fileName: String, accountScope: String): Boolean =
        accountTravelBookPrefixes(accountScope).any { prefix ->
            if (prefix.endsWith('-')) fileName.startsWith(prefix) else fileName == prefix
        }

    fun purgeAccountArtifacts(
        noBackupDir: File,
        cacheDir: File?,
        accountScope: String,
    ): OfflineCleanupReport {
        require(accountScope.isNotBlank()) { "accountScope must not be blank" }
        var removed = 0
        var failed = 0
        var skippedSymlinks = 0

        fun deleteSafely(file: File) {
            val path = file.toPath()
            if (Files.isSymbolicLink(path)) {
                skippedSymlinks++
                return
            }
            if (!Files.exists(path) || !Files.isRegularFile(path)) return
            overwriteSmallFile(file)
            if (file.delete()) {
                removed++
            } else {
                failed++
            }
        }

        if (noBackupDir.isDirectory && !Files.isSymbolicLink(noBackupDir.toPath())) {
            noBackupDir.listFiles()?.forEach { child ->
                if (isAccountOwnedRootFile(child.name, accountScope)) {
                    deleteSafely(child)
                }
            }
            val travelBooks = File(noBackupDir, "travel-books")
            if (travelBooks.isDirectory && !Files.isSymbolicLink(travelBooks.toPath())) {
                travelBooks.listFiles()?.forEach { child ->
                    if (isAccountOwnedTravelBookFile(child.name, accountScope)) {
                        deleteSafely(child)
                    }
                }
            }
        }

        if (cacheDir != null && cacheDir.isDirectory && !Files.isSymbolicLink(cacheDir.toPath())) {
            val postcards = File(cacheDir, "tf105-postcards")
            if (postcards.isDirectory && !Files.isSymbolicLink(postcards.toPath())) {
                postcards.listFiles()?.forEach { child ->
                    deleteSafely(child)
                }
            }
        }

        return OfflineCleanupReport(
            removedFiles = removed,
            failedFiles = failed,
            skippedSymlinks = skippedSymlinks,
        )
    }

    private fun overwriteSmallFile(file: File) {
        val len = file.length()
        if (len !in 1L..MAX_WIPE_BYTES) return
        try {
            RandomAccessFile(file, "rw").use { raf ->
                val zeros = ByteArray(minOf(len.toInt(), 8192))
                var remaining = len
                raf.seek(0)
                while (remaining > 0) {
                    val chunk = minOf(remaining, zeros.size.toLong()).toInt()
                    raf.write(zeros, 0, chunk)
                    remaining -= chunk
                }
                raf.fd.sync()
            }
        } catch (_: IOException) {
            // Best-effort overwrite before unlink.
        }
    }
}
