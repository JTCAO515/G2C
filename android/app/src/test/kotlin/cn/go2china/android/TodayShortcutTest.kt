package cn.go2china.android

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.tools.*
import cn.go2china.android.hk.tools.Page
import cn.go2china.android.hk.trips.todayShortcuts
import cn.go2china.android.shell.*
import org.junit.Assert.*
import org.junit.Test

class TodayShortcutTest {
    private class Session(override val scope: String) : HkClient {
        var active = true
        override fun isCurrent() = active
        override fun execute(request: HkRequest): Nothing = error("Opening a page must not call a service")
    }

    @Test fun bilingualLabelsOpenExactDestinationsOnceAndBackPreservesTrips() {
        for (language in listOf("en", "zh")) {
            val session = Session(language)
            val nav = AppNavigation { error("A Today shortcut must not replace the Trips tab") }
            val kit = Toolkit(session, language, nav)
            val tools = todayShortcuts(todayRoutes.keys)
            val labels = if (language == "zh") listOf("打车", "地铁", "出示卡", "翻译")
                else listOf("Ride", "Metro", "Show card", "Translate")
            assertEquals(labels, tools.map { it.title(kit.zh) })
            val destinations = listOf(Page.Ride, Page.Metro, Page.Cards, Page.Face)
            tools.forEachIndexed { index, tool ->
                nav.openToday(tool)
                nav.openToday(TodayTool.Nearby)
                kit.consumeTodayTool()
                kit.consumeTodayTool()
                assertEquals(destinations[index], kit.path.single().page)
                assertNull(nav.todayTool)
                assertNull(nav.tool)
                kit.back()
                kit.consumeTodayTool()
                assertTrue(kit.path.isEmpty())
            }
            assertFalse(nav.canSendToLio)
            assertFalse(kit.allowed(Tool.Translate))
            assertFalse(kit.allowed(Tool.Speech))
        }
    }

    @Test fun fallbackOrderFollowsOnlyRoutableScreens() {
        val all = todayRoutes.keys
        assertEquals(listOf(TodayTool.Ride, TodayTool.Metro, TodayTool.Cards, TodayTool.Translate),
            todayShortcuts(all - TodayTool.Face))
        assertEquals(listOf(TodayTool.Metro, TodayTool.Face, TodayTool.Nearby, TodayTool.Scan),
            todayShortcuts(all - TodayTool.Ride - TodayTool.Cards))
        assertEquals(listOf(TodayTool.Nearby, TodayTool.Scan, TodayTool.Roadbook),
            todayShortcuts(setOf(TodayTool.Roadbook, TodayTool.Scan, TodayTool.Nearby)))
        assertTrue(todayShortcuts(emptySet()).isEmpty())
    }

    @Test fun nestedBackAndSessionChangesDoNotReplayOrOpenForANewAccount() {
        val original = Session("A")
        val nav = AppNavigation { error("No tab navigation") }
        val kit = Toolkit(original, "en", nav)
        nav.openToday(TodayTool.Ride)
        kit.consumeTodayTool()
        kit.open(Page.TaxiCards)
        kit.back()
        assertEquals(Page.Ride, kit.path.single().page)
        kit.back()
        nav.openToday(TodayTool.Metro)
        original.active = false
        kit.consumeTodayTool()
        assertTrue(kit.path.isEmpty())
        assertNull(nav.todayTool)
        val other = Toolkit(Session("B"), "zh", AppNavigation { error("No tab navigation") })
        other.consumeTodayTool()
        assertTrue(other.path.isEmpty())
    }

    @Test fun unrelatedToolRequestsAndTheSixHomeShortcutsStayIntact() {
        assertEquals(listOf(Page.Scan, Page.Translate, Page.Ride, Page.Transport, Page.Roadbook, Page.Nearby), quick)
        val opened = mutableListOf<AppDestination>()
        val nav = AppNavigation { opened += it }
        val kit = Toolkit(Session("A"), "en", nav)
        nav.openToday(TodayTool.Face)
        nav.open(AppDestination.Roadbook)
        kit.consumeTodayTool()
        assertTrue(kit.path.isEmpty())
        assertEquals(AppDestination.Roadbook, nav.tool)
        assertEquals(listOf(AppDestination.Trips), opened)
        nav.consumeTool()
        nav.open(AppDestination.Transport)
        kit.consumeTodayTool()
        assertEquals(AppDestination.Transport, nav.tool)
        assertEquals(AppDestination.Toolkit, opened.last())
    }
}
