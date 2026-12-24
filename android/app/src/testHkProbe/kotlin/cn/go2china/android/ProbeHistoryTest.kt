package cn.go2china.android

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkResponse
import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.hk.lio.*
import cn.go2china.android.hk.me.MeApi
import cn.go2china.android.hk.me.profile
import cn.go2china.android.hk.trips.Journey as ReadJourney
import cn.go2china.android.hk.trips.RecapPlaces
import cn.go2china.android.hk.trips.Roadbook
import cn.go2china.android.hk.trips.Trips
import cn.go2china.android.hk.trips.history
import cn.go2china.android.hk.trips.visitPage
import cn.go2china.android.journey.Outcome
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.io.IOException
import java.time.ZoneId
import javax.crypto.KeyGenerator

class ProbeHistoryTest {
    @get:Rule val folder = TemporaryFolder()
    private val owner = "tf105-offline-History"
    private val history = HistorySample(owner)
    private fun login() = ProbeClient(ProbeMode.History, owner, history = history)
    private fun chat(client: ProbeClient) = LioChat(client, folder.root)

    @Test fun exclusiveCursorLoadsThreeDisjointPagesInTheOriginalChat() {
        val client = login()
        val service = chat(client)
        val latest = service.refresh().page!!
        val cid = latest.conversationId!!
        val cursor = latest.nextBefore!!
        assertTrue(LioWire.timeline(cid, cursor).path.endsWith("%3AJ26"))
        val previous = service.page(cid, cursor)
        val first = service.page(cid, previous.nextBefore!!)
        assertEquals(listOf(20, 20, 5), listOf(latest, previous, first).map { it.messages.size })
        assertNull(first.nextBefore)
        val all = first.messages + previous.messages + latest.messages
        assertEquals((1..45).map { "J" + it.toString().padStart(2, '0') }, all.map { it.text.take(3) })
        assertEquals(45, all.distinctBy { it.messageId }.size)
        assertTrue(service.page(cid, all.first().messageId).messages.isEmpty())
        assertEquals("completed", service.details(first, all.first()).draft().status)
        assertFalse(service.supportOffered(first, all.first()))
        assertEquals(cid, service.continueReading(first).page!!.conversationId)
        assertNull(Trips(client).history(4, cid).current)
        val updated = service.send("Dinner?", "en", latest).page!!
        assertEquals(cid, updated.conversationId)
        assertEquals(previous.messages.map { it.messageId }, service.page(cid, cursor).messages.map { it.messageId })
        client.close()
        assertThrows(HkSessionLost::class.java) { service.page(cid, cursor) }

        val b = ProbeClient(ProbeMode.Empty, "tf105-offline-Empty")
        assertTrue(chat(b).refresh().page!!.messages.isEmpty())
        assertEquals(400, b.execute(LioWire.timeline(cid, cursor)).status)
        assertThrows(IllegalArgumentException::class.java) { chat(b).continueReading(latest) }
        assertEquals("Sky", MeApi(b).profile().name)
        b.close()
        val back = login()
        assertEquals("River", MeApi(back).profile().name)
        val resumed = chat(back)
        val last = resumed.refresh().page!!
        assertEquals(cid, last.conversationId)
        val middle = resumed.page(cid, last.nextBefore!!)
        val oldest = resumed.page(cid, middle.nextBefore!!)
        assertNull(oldest.nextBefore)
        assertEquals((all + updated.messages.last()).map { it.messageId },
            (oldest.messages + middle.messages + last.messages).map { it.messageId })
        assertEquals("Dinner?", last.messages.last().text)
        assertThrows(IllegalArgumentException::class.java) { resumed.continueReading(latest) }
    }

    @Test fun lostReceiptOnThirdPageSettlesOnlyAfterReadingTheOriginalWithoutResend() {
        val origin = login()
        val calls = mutableListOf<HkRequest>()
        fun trace(client: ProbeClient) = object : HkClient by client {
            override fun execute(request: HkRequest): HkResponse {
                calls += request
                val response = client.execute(request)
                if (request.method == "POST") throw IOException("Lost after acceptance")
                return response
            }
        }
        val service = LioChat(trace(origin), folder.root)
        val latest = service.page()
        assertThrows(IOException::class.java) { service.send("Dinner?", "en", latest) }
        val original = Recovery(origin, folder.root).load()!!.key
        for (i in 1..40) {
            assertEquals(200, origin.execute(LioSend.create("after-$i", "Next?", "en").post()).status)
        }
        origin.close()
        val resumed = trace(login())
        val chat = LioChat(resumed, folder.root)
        val first = chat.refresh()
        assertEquals(LioChat.Notice.Accepted, first.notice)
        assertEquals(original.messageId, Recovery(resumed, folder.root).load()!!.key.messageId)
        assertEquals(LioChat.Notice.Unknown, chat.send("Again?", "en", first.page!!).notice)
        assertEquals(LioChat.Notice.Ready, chat.refresh().notice)
        assertNull(Recovery(resumed, folder.root).load())
        assertEquals(1, calls.count { it.method == "POST" })
        assertEquals(listOf(original.lookup().path, original.lookup().path),
            calls.map { it.path }.filter { it.startsWith("/v4/lio/messages?") })
    }

    @Test fun oneExplicitEarlierFailureIsScopedAndDoesNotAdvanceTheCursor() {
        val client = login()
        val service = chat(client)
        val latest = service.refresh().page!!
        val query = LioWire.timeline(latest.conversationId, latest.nextBefore!!)
        client.toggleEarlierFailure()
        assertEquals(400, client.execute(LioWire.timeline(before = "missing")).status)
        assertEquals(latest.nextBefore, service.refresh().page!!.nextBefore)
        assertTrue(client.failEarlier)
        assertEquals(503, assertThrows(HkFailure::class.java) {
            service.page(latest.conversationId, latest.nextBefore)
        }.status)
        assertFalse(client.failEarlier)
        val previous = service.page(latest.conversationId, latest.nextBefore)
        assertEquals("J06", previous.messages.first().text.take(3))
        assertEquals("J25", previous.messages.last().text.take(3))
        assertEquals(200, client.execute(query).status)
        client.toggleEarlierFailure()
        client.close()
        assertEquals(200, login().execute(query).status)
        val other = ProbeClient(ProbeMode.Empty)
        other.toggleEarlierFailure()
        assertFalse(other.failEarlier)
    }

    @Test fun earlierReaderKeepsTheSamePageOnFailureAndAnchorsBothNewPages() {
        val client = login()
        val service = chat(client)
        val initial = service.page()
        val read = EarlierMessages(client, initial)
        client.toggleEarlierFailure()
        val failed = read.read(service)
        assertTrue(failed.retry)
        assertSame(initial, failed.page)
        assertTrue(read.appliesTo(failed.page))
        val retry = read.read(service)
        assertFalse(retry.retry)
        val middle = retry.page!!
        assertEquals(40, middle.messages.size)
        assertEquals(middle.messages.first().messageId, retry.firstInserted)
        assertEquals("J06", middle.messages.first().text.take(3))
        assertFalse(read.appliesTo(middle))
        val first = EarlierMessages(client, middle).read(service)
        val all = first.page!!
        assertEquals(45, all.messages.size)
        assertEquals(all.messages.first().messageId, first.firstInserted)
        assertEquals("J01", all.messages.first().text.take(3))
        assertNull(all.nextBefore)
        assertEquals(initial.conversationId, all.conversationId)
    }

    @Test fun rejectForeignAndInvalidCursorsInsteadOfSilentlyStartingOver() {
        val client = login()
        val p = chat(client).page()
        val other = ProbeClient(ProbeMode.History, "different")
        assertEquals(400, other.execute(LioWire.timeline(p.conversationId)).status)
        assertEquals(400, other.execute(LioWire.timeline(before = p.nextBefore)).status)
        assertThrows(IllegalArgumentException::class.java) { history.forOwner(other.scope) }
        for (query in listOf("before=", "before=missing", "before=%", "limit=20",
            "before=${p.nextBefore}&before=${p.nextBefore}", "conversation_id=")) {
            assertEquals(query, 400, client.execute(HkRequest("GET", "/v4/lio/timeline?$query")).status)
        }
    }

    @Test fun aFullPageAloneDoesNotImplyAnotherPage() {
        val client = ProbeClient(ProbeMode.Empty)
        val chat = chat(client)
        assertNull(chat.page().nextBefore)
        for (n in 1..41) {
            val id = "m$n"
            assertEquals(200, client.execute(LioSend.create(id, id, "en").post()).status)
            if (n !in listOf(1, 20, 21, 40, 41)) continue
            var page = chat.page()
            var ids = page.messages.map { it.messageId }
            repeat((n - 1) / 20) {
                page = chat.page(page.conversationId, page.nextBefore!!)
                ids = page.messages.map { it.messageId } + ids
            }
            assertNull(page.nextBefore)
            assertEquals((1..n).map { "m$it" }, ids)
        }
    }

    @Test fun onlyTheConfirmedSampleAddsOnePersistentVisitAndLeavesCompletedEmpty() {
        val key = KeyGenerator.getInstance("AES").generateKey()
        val directory = File(folder.root, "travel-books")
        val catalogue = RecapPlaces(File("src/main/assets/tf105h/LioPlaces.v1.json").readBytes())
        fun visits(client: ProbeClient): List<String> {
            val api = Trips(client)
            val journey = ReadJourney(api)
            assertEquals(Outcome.Loaded, journey.refresh())
            val book = Roadbook(api, directory) { key }
            val guide = journey.guide!!
            val zone = ZoneId.systemDefault()
            val records = book.recap(guide, zone)
            val recap = book.visitPage(journey, guide, zone, catalogue).recap
            assertEquals(3L, recap.dayCount)
            assertEquals(7, recap.planned)
            assertEquals(records.size, recap.stamps.size)
            assertEquals(records.map { it.stop.zh }, recap.publicPlaces.map { it.zh })
            assertEquals(records.map { it.stop.en }, recap.publicPlaces.map { it.en })
            return records.map { it.stop.zh + " " + it.date }
        }
        val k = ProbeClient(ProbeMode.Recap, "tf105-offline-Recap")
        assertTrue(visits(k).isEmpty())
        assertFalse(directory.exists())
        addSampleVisit(k, folder.root) { key }
        k.close()
        val d = ProbeClient(ProbeMode.Completed, "tf105-offline-Completed")
        assertThrows(IllegalArgumentException::class.java) { addSampleVisit(d, folder.root) { key } }
        assertTrue(visits(d).isEmpty())
        val back = ProbeClient(ProbeMode.Recap, k.scope)
        assertEquals(listOf("故宫博物院 $recapStart"), visits(back))
        addSampleVisit(back, folder.root) { key }
        assertEquals(1, visits(back).size)
    }
}
