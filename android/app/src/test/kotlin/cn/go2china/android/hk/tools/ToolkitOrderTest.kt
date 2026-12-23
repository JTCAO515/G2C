package cn.go2china.android.hk.tools

import org.junit.Assert.*
import org.junit.Test
import java.time.LocalDate
import java.time.LocalTime

class ToolkitOrderTest {
    @Test fun onlyUnambiguousPositiveAmountsCountAndQuantitiesAreBoundedPerRow() {
        val first = Dish("菜名", "¥12.50")
        val sameName = Dish("菜名", "¥15")
        val weight = Dish("整鱼", "¥48/斤")
        assertNull(Dish("待确认", "¥0").unitPrice)
        var order = MenuOrder().adjust(weight, 1)
        assertNull(order.subtotal)
        order = order.adjust(weight, 1).adjust(first, 1).adjust(first, 1).adjust(sameName, 1)
        assertEquals("40.00", order.subtotal!!.toPlainString())
        assertEquals(2, order.unpriced)
        assertEquals(3, order.chinese.lines().size)
        repeat(30) { order = order.adjust(first, 1) }
        assertEquals(20, order.quantity(first))
        assertEquals(1, order.quantity(sameName))
        repeat(24) { order = order.adjust(first, -1) }
        assertEquals(0, order.quantity(first))
        assertEquals("15", order.subtotal!!.toPlainString())
        order = order.adjust(sameName, -1).adjust(weight, -1).adjust(weight, -1)
        assertTrue(order.empty)
        assertNull(order.subtotal)
    }

    @Test fun bookingWindowPreviewDoesNotInventTimeOrUseExpiredRules() {
        val checked = LocalDate.of(2026, 12, 15)
        val now = checked.plusDays(8).atTime(11, 45)
        val visit = checked.plusDays(18)
        val opening = LocalTime.of(20, 0)
        val exact = releasePreview(checked, visit, 7, opening, now)!!
        assertEquals(visit.minusDays(7), exact.day)
        assertEquals(visit.minusDays(7).atTime(19, 50), exact.checkAt)
        val unknown = releasePreview(checked, visit, 7, null, now)!!
        assertNull(unknown.time)
        assertEquals(visit.minusDays(7).atTime(9, 0), unknown.checkAt)
        assertNull(releasePreview(checked, checked, 7, opening, now))
        assertNull(releasePreview(checked, checked.plusDays(37), 7, opening, now))
        assertNull(releasePreview(checked, checked.plusDays(35), 7, opening, checked.plusDays(30).atStartOfDay()))
    }
}
