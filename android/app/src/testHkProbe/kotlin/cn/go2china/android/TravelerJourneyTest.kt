package cn.go2china.android

import cn.go2china.android.hk.lio.LioChat
import cn.go2china.android.hk.me.*
import cn.go2china.android.hk.tools.Field
import cn.go2china.android.hk.tools.Form
import cn.go2china.android.hk.tools.Tool
import cn.go2china.android.hk.tools.ToolCall
import cn.go2china.android.hk.trips.*
import cn.go2china.android.hk.trips.Journey as CurrentJourney
import cn.go2china.android.journey.Outcome
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.AppNavigation
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.time.LocalDate

class TravelerJourneyTest {
    @get:Rule val folder = TemporaryFolder()

    @Test fun todaysVerifiedJourneyIncludesBookedHotelAndThreeMappedStops() {
        val account = ProbeClient(ProbeMode.Today)
        val api = Trips(account)
        val current = CurrentJourney(api)
        assertEquals(Outcome.Loaded, current.refresh())
        val guide = current.guide!!
        val today = guide.today(LocalDate.now())!!
        assertEquals(2, today.number)
        assertEquals(3, guide.days.size)
        assertEquals(3, today.stops.mapNotNull { it.point }.size)
        assertEquals("18:30", today.stops.last().time)
        val city = guide.sections.single()
        assertTrue(city.stay!!.booked)
        assertEquals("北京华尔道夫酒店", city.stay!!.name)
        assertTrue(city.stay!!.address!!.contains("金鱼胡同"))
        val row = api.listSaved(Edition.Rich).rows.single()
        assertEquals(guide.revision, api.detail(row)!!.revision)
        val reminder = api.reminders(row, setOf(Kind.closed_day, Kind.booking_release), "en").single()
        assertEquals(3, guide.reminderDay(reminder)!!.number)
    }

    @Test fun travelPhasesAndChatExamplesHaveSeparateSources() {
        val account = ProbeClient(ProbeMode.Upcoming)
        val journey = CurrentJourney(Trips(account))
        assertEquals(Outcome.Loaded, journey.refresh())
        assertTrue(journey.guide!!.start!! > LocalDate.now())
        assertEquals(listOf("北京", "上海"), journey.guide!!.sections.map { it.city })
        assertNotNull(LioChat(account, folder.root).refresh().page!!.messages.first().itinerary)
        val past = CurrentJourney(Trips(ProbeClient(ProbeMode.Completed)))
        assertEquals(Outcome.Loaded, past.refresh())
        assertTrue(past.guide!!.end!! < LocalDate.now())
    }

    @Test fun textTranslationAndStationLookupStayOffline() {
        val client = ProbeClient(ProbeMode.Today)
        fun translate(text: String) = ToolCall.prepare(client,
            Form(Tool.Translate, "en", mapOf(Field.Source to "en", Field.Words to text))).execute()
        assertTrue(translate("Hello").report!!.cards.single().text.contains("你好"))
        assertNull(translate("unavailable example").report)
        val nearby = Form(Tool.Metro, "zh", mapOf(Field.Category to "food",
            Field.MetroCity to "beijing", Field.Station to "bj001"))
        assertEquals(200, ToolCall.prepare(client, nearby).execute().status)
    }

    @Test fun feedbackUsesOnlyOriginalAccountAndExplicitSubmit() {
        val identity = ProbeClient(ProbeMode.Today)
        val chat = LioChat(identity, folder.root)
        val turn = chat.send("Dinner?", "en", chat.refresh().page!!).page!!.messages.single()
        val api = MeApi(identity)
        val feedback = Feedback(api, "Test", "Show location", message = turn.messageId)
        assertFalse(api.hasPendingFeedback())
        assertEquals(feedback.submit(), feedback.original())
        val other = MeApi(ProbeClient(ProbeMode.Empty))
        assertThrows(MeFailure::class.java) { Feedback(other, "Test", "", message = turn.messageId).submit() }
        api.profile(ProfileEdit.Name(api, "Sample"))
        assertEquals("Sample", api.profile().name)
        assertNotEquals("Sample", other.profile().name)
    }

    @Test fun navigationOnlyPrefillsAndDoesNotReuseState() {
        val opened = mutableListOf<AppDestination>()
        val nav = AppNavigation(true) { opened += it }
        nav.ask("Beijing")
        assertEquals("Beijing", nav.lioDraft)
        nav.consumeDraft()
        nav.open(AppDestination.Roadbook)
        assertEquals(AppDestination.Trips, opened.last())
        assertEquals(AppDestination.Roadbook, nav.tool)
        nav.consumeTool()
        nav.feedback("example")
        assertEquals(AppDestination.Me, opened.last())
        assertEquals("example", nav.feedbackMessageId)
        val fresh = AppNavigation { opened += it }
        assertNull(fresh.lioDraft)
        assertNull(fresh.feedbackMessageId)
        assertFalse(fresh.canSendToLio)
    }
}
