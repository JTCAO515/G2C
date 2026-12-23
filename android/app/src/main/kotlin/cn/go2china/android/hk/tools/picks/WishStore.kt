package cn.go2china.android.hk.tools.picks

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.hk.tools.*
import cn.go2china.android.hk.trips.sha
import cn.go2china.android.journey.response
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.nio.file.Files
import java.nio.file.LinkOption.NOFOLLOW_LINKS
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import java.nio.file.StandardCopyOption.REPLACE_EXISTING
import java.security.GeneralSecurityException
import java.security.ProviderException
import javax.crypto.Cipher
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

// A missing target means "not read". Only a verified empty Journey may supply WishTarget(null).
internal data class WishTarget(
    val tripId: String?,
    val placeIds: Set<String> = emptySet(),
    val stopCount: Int = placeIds.size,
    val city: String? = null,
) {
    val cityId = if (tripId == null) null else cities.entries.firstOrNull { it.value.zh == city }?.key

    init {
        require(if (tripId == null) stopCount == 0 else tripId.isNotBlank() && tripId.toByteArray().size <= 256)
        require(stopCount >= placeIds.size)
    }
}

internal enum class WishStatus { Available, Saved, InTrip, Full }

internal class WishList(val target: WishTarget, val ids: List<String>) {
    fun status(place: Pick) = when {
        place.id in target.placeIds || "place-" + place.id in target.placeIds -> WishStatus.InTrip
        place.id in ids -> WishStatus.Saved
        ids.size >= MAX_WISHES || target.stopCount >= 600 - ids.size -> WishStatus.Full
        else -> WishStatus.Available
    }
}

private const val MAX_WISHES = 100
private const val IV_SIZE = 12
private const val MAX_BYTES = 16_384

/** One encrypted file per canvas. The key is scoped to the owner and AAD also binds the trip. */
internal class WishStore(
    private val client: HkClient,
    val target: WishTarget,
    private val directory: () -> File,
    private val key: (String, Boolean) -> SecretKey,
) {
    private val owner = client.scope
    private val alias = "picks-wishes-v1-" + owner.toByteArray().sha()
    private val canvas = target.tripId?.let { "trip-" + it.toByteArray().sha() } ?: "standalone"
    private val fileName = "$alias-$canvas"
    @Volatile private var closed = false

    @Synchronized fun close() { closed = true }

    private fun active() {
        if (closed || owner.isBlank() || owner != client.scope || !client.isCurrent()) throw HkSessionLost()
    }

    // Serialize read-modify-publish across reopened dialogs. A failed read must never start a fresh file.
    fun read(catalog: Map<String, Pick>): WishList = access { file -> load(file, catalog) }

    fun add(place: Pick, catalog: Map<String, Pick>): WishList = access { file ->
        val current = load(file, catalog)
        if (current.status(place) != WishStatus.Available) return@access current
        val ids = current.ids + place.id
        val data = obj("version" to "1", "places" to array(*ids.toTypedArray())).toString().toByteArray()
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key(alias, current.ids.isEmpty()))
        cipher.updateAAD(fileName.toByteArray())
        require(cipher.iv.size == IV_SIZE)
        val encrypted = cipher.iv + cipher.doFinal(data)
        val temp = File.createTempFile("wish-", ".tmp", file.parentFile)
        try {
            FileOutputStream(temp).use { out -> out.write(encrypted); out.fd.sync() }
            synchronized(this) {
                active()
                Files.move(temp.toPath(), file.toPath(), ATOMIC_MOVE, REPLACE_EXISTING)
            }
        } finally {
            Files.deleteIfExists(temp.toPath())
        }
        load(file, catalog).also { if (it.ids != ids) throw IOException("Wishlist readback failed") }
    }

    private fun load(file: File, catalog: Map<String, Pick>): WishList {
        if (Files.notExists(file.toPath(), NOFOLLOW_LINKS)) return WishList(target, emptyList())
        require(Files.isRegularFile(file.toPath(), NOFOLLOW_LINKS) && file.length() in 29L..MAX_BYTES.toLong())
        val raw = file.readBytes()
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(alias, false), GCMParameterSpec(128, raw, 0, IV_SIZE))
        cipher.updateAAD(fileName.toByteArray())
        val record = response(cipher.doFinal(raw, IV_SIZE, raw.size - IV_SIZE))
        record.expect("version", "1")
        require(record.keySet() == setOf("version", "places"))
        val ids = record.list("places", MAX_WISHES).map { it.str() }
        require(ids.isNotEmpty() && ids.all { it in catalog } && ids.distinct().size == ids.size)
        return WishList(target, ids)
    }

    private fun access(action: (File) -> WishList): WishList = synchronized(WishStore::class.java) {
        active()
        try {
            action(File(directory(), fileName)).also { active() }
        } catch (failure: GeneralSecurityException) {
            throw IOException("Wishlist protection unavailable", failure)
        } catch (failure: ProviderException) {
            throw IOException("Wishlist key unavailable", failure)
        } catch (failure: SecurityException) {
            throw IOException("Wishlist access denied", failure)
        } catch (failure: IllegalArgumentException) {
            throw IOException("Invalid wishlist", failure)
        }
    }
}
