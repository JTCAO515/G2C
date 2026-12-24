package cn.go2china.android.hk.tools.picks

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkSessionLost
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.io.IOException
import java.security.KeyStoreException
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey

class WishStoreTest {
    @get:Rule val files = TemporaryFolder()
    private class Session(override var scope: String) : HkClient {
        var active = true
        override fun isCurrent() = active
        override fun execute(request: HkRequest): Nothing = error("Local wishlist must not call the server")
    }

    private val account = Session("user-a")
    private val target = WishTarget("trip-1", city = "北京")
    private val picks = readPicks(File("src/main/assets", PICKS_FILE).readBytes(), emptySet())
    private val catalog = picks.associateBy { it.id }
    private val place = picks.first()
    private val keys = mutableMapOf<String, SecretKey>()

    private fun key(alias: String, create: Boolean): SecretKey {
        return keys[alias] ?: if (create) KeyGenerator.getInstance("AES").generateKey().also { keys[alias] = it }
            else throw KeyStoreException()
    }

    private fun store(plan: WishTarget = target, session: Session = account) =
        WishStore(session, plan, { files.root }, ::key)

    @Test fun savesOnlyHereAndReopeningDoesNotDuplicateOrRewrite() {
        val first = store()
        assertTrue(first.read(catalog).ids.isEmpty())
        assertEquals(WishStatus.Saved, first.add(place, catalog).status(place))
        val file = files.root.listFiles()!!.single()
        val saved = file.readBytes()
        assertFalse(file.name.contains("user-a") || file.name.contains("trip-1"))
        assertFalse(saved.decodeToString().contains(place.id))
        assertEquals(listOf(place.id), store().add(place, catalog).ids)
        assertArrayEquals(saved, file.readBytes())
        assertEquals(listOf(place.id, picks[1].id), first.add(picks[1], catalog).ids)
        assertEquals(1, keys.size)
    }

    @Test fun plansAndPersonalListAreSeparateEvenWhenTripIsCalledStandalone() {
        val personal = store(WishTarget(null))
        personal.add(place, catalog)
        assertTrue(store(WishTarget("standalone")).read(catalog).ids.isEmpty())
        assertTrue(store().read(catalog).ids.isEmpty())
        store().add(picks[1], catalog)
        assertEquals(listOf(place.id), personal.read(catalog).ids)
        assertTrue(store(session = Session("user-b")).read(catalog).ids.isEmpty())
        assertEquals(listOf(picks[1].id), store(session = Session("user-a")).read(catalog).ids)
        assertEquals("beijing", target.cityId)
        assertNull(WishTarget(null, city = "北京").cityId)
        assertNull(WishTarget("other", city = "unknown").cityId)
        assertThrows(IllegalArgumentException::class.java) { WishTarget("") }
        assertThrows(IllegalArgumentException::class.java) { WishTarget(null, setOf(place.id)) }
    }

    @Test fun scheduledPlaceAndCanvasLimitsAreCheckedBeforeSaving() {
        for (id in listOf(place.id, "place-" + place.id)) {
            val scheduled = store(WishTarget("trip", setOf(id)))
            assertEquals(WishStatus.InTrip, scheduled.add(place, catalog).status(place))
        }
        assertEquals(WishStatus.Full, store(WishTarget("trip", stopCount = 600)).add(place, catalog).status(place))
        assertTrue(files.root.listFiles()!!.isEmpty())
        val nearLimit = store(WishTarget("trip", stopCount = 599))
        assertEquals(WishStatus.Saved, nearLimit.add(place, catalog).status(place))
        assertEquals(WishStatus.Full, nearLimit.add(picks[1], catalog).status(picks[1]))
        assertEquals(WishStatus.Full, WishList(target, picks.take(100).map { it.id }).status(picks[100]))
    }

    @Test fun staleSessionOrPlanCannotCommitEvenAfterEncryptionStarts() {
        val old = store()
        old.close()
        assertThrows(HkSessionLost::class.java) { old.add(place, catalog) }
        val stale = WishStore(account, target, { files.root }) { alias, create ->
            key(alias, create).also { account.active = false }
        }
        assertThrows(HkSessionLost::class.java) { stale.add(place, catalog) }
        account.active = true
        account.scope = "user-b"
        assertThrows(HkSessionLost::class.java) { stale.read(catalog) }
        assertTrue(files.root.listFiles()!!.isEmpty())
    }

    @Test fun ciphertextMovedBetweenCanvasesOrCorruptedNeverGetsOverwritten() {
        val first = store()
        first.add(place, catalog)
        val original = files.root.listFiles()!!.single()
        val other = store(WishTarget("other"))
        other.add(picks[1], catalog)
        val moved = files.root.listFiles()!!.single { it != original }
        original.copyTo(moved, overwrite = true)
        assertThrows(IOException::class.java) { other.add(picks[2], catalog) }
        assertArrayEquals(original.readBytes(), moved.readBytes())
        val broken = original.readBytes().also { it[0] = (it[0].toInt() xor 1).toByte() }
        original.writeBytes(broken)
        assertThrows(IOException::class.java) { first.add(picks[2], catalog) }
        assertArrayEquals(broken, original.readBytes())
    }

    @Test fun lostKeyOrUnknownCatalogIdNeverResetsTheList() {
        val original = store()
        original.add(place, catalog)
        val file = files.root.listFiles()!!.single()
        val saved = file.readBytes()
        assertThrows(IOException::class.java) { original.add(picks[1], catalog - place.id) }
        keys.clear()
        assertThrows(IOException::class.java) { original.add(picks[1], catalog) }
        assertTrue(keys.isEmpty())
        assertArrayEquals(saved, file.readBytes())
    }

    @Test fun readbackFailureCannotReturnSaved() {
        val interrupted = WishStore(account, target, { files.root }) { alias, create ->
            if (!create) throw KeyStoreException()
            key(alias, true)
        }
        assertThrows(IOException::class.java) { interrupted.add(place, catalog) }
        assertEquals(listOf(place.id), store().read(catalog).ids)
    }
}
