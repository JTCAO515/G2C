package cn.go2china.android

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.hk.lio.LioChat
import cn.go2china.android.hk.lio.LioWire
import cn.go2china.android.hk.me.MeApi
import cn.go2china.android.hk.me.avatar
import cn.go2china.android.hk.me.profile
import cn.go2china.android.hk.tools.Field
import cn.go2china.android.hk.tools.Form
import cn.go2china.android.hk.tools.Tool
import cn.go2china.android.hk.tools.ToolCall
import cn.go2china.android.hk.trips.Journey as HkJourney
import cn.go2china.android.hk.trips.Trips
import cn.go2china.android.journey.Outcome
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class ProbeClientTest {
    @get:Rule val folder = TemporaryFolder()

    @Test fun sameSessionDrivesAllFourConsumersAndCannotSurviveLogout() {
        val client = ProbeClient()
        val chat = LioChat(client, folder.root)
        val empty = chat.refresh().page!!
        assertNull(empty.conversationId)
        val sent = chat.send("Dinner?", "en", empty)
        assertEquals(LioChat.Notice.Ready, sent.notice)
        assertTrue(sent.page!!.messages.single().answer.contains("18:30"))
        assertEquals(sent.page!!.conversationId, chat.refresh().page!!.conversationId)

        val trips = HkJourney(Trips(client))
        assertEquals(Outcome.Loaded, trips.refresh())
        assertNull(trips.view!!.journeyId)

        val form = Form(Tool.Currency, "en", mapOf(Field.From to "USD", Field.To to "CNY", Field.Amount to "100"))
        val call = ToolCall.prepare(client, form)
        assertTrue(call.execute().report!!.cards.single().text.contains("640.00 CNY"))
        assertEquals("already_sent", call.execute().error)

        val me = MeApi(client)
        assertEquals("River", me.profile().name)
        assertEquals("koi", me.avatar())
        assertEquals(404, client.execute(HkRequest("GET", "/v1/unsupported")).status)
        client.close()
        assertFalse(me.current())
        assertThrows(HkSessionLost::class.java) { client.execute(LioWire.timeline()) }
        val next = ProbeClient()
        assertNotEquals(client.scope, next.scope)
        assertTrue(LioChat(next, folder.root).refresh().page!!.messages.isEmpty())
    }
}
