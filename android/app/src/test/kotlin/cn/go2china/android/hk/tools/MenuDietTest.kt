package cn.go2china.android.hk.tools

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.me.CardKind
import cn.go2china.android.hk.me.Food
import cn.go2china.android.hk.me.MenuDietCards
import cn.go2china.android.hk.me.PocketCard
import cn.go2china.android.hk.me.Wallet
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import java.util.UUID

class MenuDietTest {
    private class Client : HkClient {
        override var scope = "synthetic"
        var current = true
        val requests = mutableListOf<HkRequest>()
        override fun isCurrent() = current
        override fun execute(request: HkRequest): HkResponse {
            requests.add(request)
            val bytes = """{"version":"MENU.1","truncated":false,"items":[
              {"id":"l0","kind":"dish","name_zh":"菜甲","name_en":"Example A","summary_en":"","price_text":"¥38","contains":{"peanut":"likely","soy":"possible"},"spice":null},
              {"id":"l1","kind":"unclear","price_text":null}]}""".toByteArray()
            return HkResponse(200,bytes,mapOf("Content-Type" to "application/json","X-Request-ID" to UUID.randomUUID().toString()))
        }
    }

    private val client = Client()
    private val diet = MenuDiet(client)
    private val dish = Dish("菜甲","¥38")
    private val order = MenuOrder().adjust(dish,1)
    private val choices = MenuChoices(setOf(Food.Peanut,Food.NoSpicy))

    @Test fun selectedDietNeverEntersMenuRequestOrReceipt() {
        diet.choose(client,choices)
        val photo = byteArrayOf(-1,-40,-1,0,0,0,-1,-39)
        fun read() = ToolCall.prepare(client,Form(Tool.Menu,"en",emptyMap(),photo,100 to 100)).execute()
        val first = read()
        assertNull(first.error)
        val ordered = MenuOrder().adjust(first.report!!.cards.mapNotNull { it.dish }.single(),1)
        assertFalse(ordered.chinese.contains("花生"))
        assertFalse(first.report.cards.any { it.text.contains("No chilli") })
        diet.clear()
        assertNull(read().error)
        val bodies = client.requests.map { request ->
            assertEquals("/v1/tools/menu/explain",request.path)
            assertEquals("POST",request.method)
            assertEquals(mapOf("Accept" to "application/json"),request.headers)
            val json = JsonParser.parseString(request.body!!.decodeToString()).asJsonObject
            assertEquals(setOf("version","media","request_id"),json.keySet())
            json.remove("request_id")
            json
        }
        assertEquals(2,bodies.size)
        assertEquals(bodies.first(),bodies.last())
    }

    @Test fun noAutomaticDisclosureOrCarryOver() {
        assertNull(diet.review(client,order))
        diet.choose(client,choices)
        assertNull(diet.review(client,MenuOrder()))
        val canceled = diet.review(client,order)!!
        diet.cancel()
        assertNull(diet.confirm(client,order,canceled))
        val pending = diet.review(client,order)!!
        assertNull(diet.confirm(client,order.adjust(dish,1),pending))
        assertNull(diet.confirm(client,order,pending))
        val beforeEdit = diet.review(client,order)!!
        diet.choose(client,choices.toggle(Food.Peanut))
        assertNull(diet.confirm(client,order,beforeEdit))
        val active = diet.review(client,order)!!
        val shown = diet.confirm(client,order,active)!!
        assertFalse(shown.chinese.contains("花生"))
        assertTrue(shown.chinese.contains("请不要放辣椒"))
        assertNull(diet.confirm(client,order,active))
        val late = diet.review(client,order)!!
        diet.clear()
        assertNull(diet.confirm(client,order,late))
        assertTrue(diet.choices.empty)
        assertTrue(client.requests.isEmpty())
    }

    @Test fun walletProjectsConfirmedFoodsOnly() {
        val label = "private-label"
        val food = PocketCard(UUID.randomUUID().toString(),CardKind.FOOD,label,label,"","",choices.foods,true)
        val phrase = PocketCard(UUID.randomUUID().toString(),CardKind.PHRASE,"","","private-phrase","",emptySet(),false)
        val wallet = Wallet.empty().save(food).save(phrase)
        val before = wallet.encode()
        val fromWallet = MenuDietCards.confirmedFoods(wallet)
        assertEquals(listOf(choices.foods),fromWallet)
        assertTrue(diet.choices.empty)
        diet.choose(client,MenuChoices(fromWallet.single()))
        val shown = diet.confirm(client,order,diet.review(client,order)!!)!!
        assertTrue(shown.chinese.contains("花生"))
        assertTrue(shown.chinese.contains("请不要共用锅和油"))
        assertTrue(shown.chinese.contains(dish.name))
        assertFalse(shown.chinese.contains("private"))
        assertFalse(shown.chinese.contains(food.key))
        assertFalse(shown.chinese.contains(client.scope))
        assertFalse(shown.toString().contains("花生"))
        diet.clear()
        assertArrayEquals(before,wallet.encode())
        assertTrue(client.requests.isEmpty())
    }

    @Test fun changedOwnerAndSameAccountNewLoginRejectPreviousReview() {
        for (change in 0..2) {
            val owner = Client()
            val selection = MenuDiet(owner)
            selection.choose(owner,choices)
            val review = selection.review(owner,order)!!
            val next = when (change) {
                0 -> Client()
                1 -> owner.apply { current = false }
                else -> owner.apply { scope = "other" }
            }
            assertNull(selection.confirm(next,order,review))
            assertNull(selection.review(next,order))
            assertTrue(MenuDiet(next).choices.empty)
        }
    }

    @Test fun spiceNotesAreExclusiveAndTotalsStayIndependent() {
        val mild = choices.toggle(MenuNote.LessChilli)
        assertFalse(Food.NoSpicy in mild.foods)
        val noSpice = mild.toggle(Food.NoSpicy)
        assertFalse(MenuNote.LessChilli in noSpice.notes)
        diet.choose(client,noSpice.toggle(MenuNote.NoScallion))
        val ordered = order.adjust(Dish("菜乙","¥22"),1).adjust(Dish("菜丙","¥48/斤"),1)
        val shown = diet.confirm(client,ordered,diet.review(client,ordered)!!)!!
        assertTrue(shown.chinese.contains("请不要放葱。"))
        assertTrue(shown.chinese.contains("请不要放辣椒。"))
        assertFalse(shown.chinese.contains("少放辣"))
        assertEquals("60",ordered.subtotal!!.toPlainString())
        assertEquals(1,ordered.unpriced)
        assertEquals(3,ordered.chinese.lines().size)
        assertTrue(client.requests.isEmpty())
    }

    @Test fun walletImportIsOptInMarkedAndClearedByManualEditClearOrAccountSwitch() {
        val owner = Client()
        val session = MenuDiet(owner)
        assertFalse(session.importedFromWallet)
        assertTrue(session.choices.empty)

        // Empty import refused and never sets imported state.
        assertFalse(session.importFromWallet(owner,emptySet()))
        assertFalse(session.importedFromWallet)

        // Explicit import marks source, cancels previous review, preserves approved Chinese copy only.
        val label = "private-wallet-name"
        val wallet = Wallet.empty().save(PocketCard(UUID.randomUUID().toString(),CardKind.FOOD,label,label,"","",choices.foods,true))
        val foods = MenuDietCards.confirmedFoods(wallet).single()
        assertTrue(session.importFromWallet(owner,foods))
        assertTrue(session.importedFromWallet)
        assertEquals(foods,session.choices.foods)
        val pendingReview = session.review(owner,order)!!
        assertTrue(session.importFromWallet(owner,setOf(Food.Peanut)))
        assertNull(session.confirm(owner,order,pendingReview))
        val shown = session.confirm(owner,order,session.review(owner,order)!!)!!
        assertTrue(shown.chinese.contains("花生"))
        assertFalse(shown.chinese.contains(label))

        // Manual edit clears wallet-import flag.
        session.choose(owner,MenuChoices(setOf(Food.NoCoriander)))
        assertFalse(session.importedFromWallet)

        // Re-import then clear resets both flag and choices.
        assertTrue(session.importFromWallet(owner,foods))
        session.clear()
        assertFalse(session.importedFromWallet)
        assertTrue(session.choices.empty)

        // Account switch rejects import and clears state.
        assertTrue(session.importFromWallet(owner,foods))
        val other = Client().apply { scope = "other-account" }
        assertFalse(session.importFromWallet(other,foods))
        assertFalse(session.importedFromWallet)
        assertTrue(session.choices.empty)
    }
}
