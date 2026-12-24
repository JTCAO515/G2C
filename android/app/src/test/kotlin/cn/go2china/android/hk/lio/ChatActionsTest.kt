package cn.go2china.android.hk.lio

import cn.go2china.android.journey.*
import org.junit.Assert.*
import org.junit.Test

class ChatActionsTest {
    private val examples = response(requireNotNull(javaClass.getResourceAsStream("/hk/lio/exploration.json")).use { it.readBytes() })
    private fun sample(key: String) = LioWire.decodeTimeline(examples.field(key).toString().toByteArray()).messages.single()

    @Test fun jointDraftUsesWireOrderAndCannotCarryStaleOptions() {
        val message = sample("en")
        val group = message.sections.mapNotNull { it.group }.single()
        val choices = QuestionChoices(listOf(group))
        val last = choices.toggle(emptySet(), group, group.options.last())
        val both = choices.toggle(last, group, group.options.first())
        assertEquals("Interests: History\nInterests: Nature", choices.jointReply(both))
        assertEquals("Interests: Nature", choices.jointReply(choices.toggle(both, group, group.options.first())))
        assertEquals("Make a plan now", message.sections.last().exits.last().label)
        val other = sample("en").sections.mapNotNull { it.group }.single()
        invalid { choices.toggle(last, other, other.options.first()) }
        val single = ReplyGroup(group.key, false, group.options)
        val selection = QuestionChoices(listOf(single))
        assertEquals("Interests: Food", selection.jointReply(selection.toggle(last, single, group.options[1])))
    }

    @Test fun rejectMismatchedOrHiddenActionFields() {
        val raw = examples.field("en").toString()
        for (bad in listOf(raw.replace("interests.food", "other.food"),
            raw.replace("interests.food", "interests.history"),
            raw.replace("Interests: Food", "First\\nSecond"))) {
            invalid { LioWire.decodeTimeline(bad.toByteArray()) }
        }
    }

    @Test fun tripCardIsReadOnlyAndVersionBound() {
        val trip = sample("structured4_dated").itinerary!!
        assertEquals("Museum（博物馆）", trip.days.first().single().label)
        assertEquals("14:00", trip.days.first().single().time)
        assertEquals("原有行程 / old trip", sample("legacy_card2").itinerary!!.title)
        val raw = examples.field("structured4_dated").toString()
        invalid { LioWire.decodeTimeline(raw.replace("structured.4", "structured.3").toByteArray()) }
        invalid { LioWire.decodeTimeline(raw.replace("14:00", "77:99").toByteArray()) }
    }

    @Test fun portraitUsesTheActualState() {
        fun portrait(status: String, answer: String = "", activity: String? = null) =
            LioMessage("m", "q", answer, status, null, null, emptyList(), activity = activity).portrait()
        assertEquals(Portrait.Idle, portrait("sending"))
        assertEquals(Portrait.Thinking, portrait("answering"))
        assertEquals(Portrait.Searching, portrait("answering", activity = "checking_places"))
        assertEquals(Portrait.Speaking, portrait("answering", "first words"))
        assertEquals(Portrait.Idle, portrait("completed", "done"))
        assertEquals(Portrait.Idle, portrait("failed"))
    }

    @Test fun explicitProgressOnlyObservesAnActiveReplyAndStopsAtBudget() {
        val schedule = ReplySchedule()
        val queued = LioMessage("m", "q", "", "sending", null, null, emptyList())
        val reading = LioMessage("m", "q", "first", "answering", null, null, emptyList())
        assertTrue(schedule.next(queued, 0)!!.probe)
        assertFalse(schedule.next(queued, 2100)!!.probe)
        assertEquals(700L, schedule.next(reading, 2600)!!.waitMs)
        assertEquals(1000L, schedule.next(reading, 6400)!!.waitMs)
        assertEquals(2000L, schedule.next(reading, 12000)!!.waitMs)
        assertNull(schedule.next(queued, 60000))
        assertNull(schedule.next(sample("en"), 0))
    }
}
