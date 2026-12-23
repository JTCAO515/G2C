package cn.go2china.android.hk.tools

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.me.Food
import cn.go2china.android.hk.tools.MenuCertainty.*
import cn.go2china.android.hk.tools.MenuDietFlag.*
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import java.util.UUID

class MenuDietMatchTest {
    private val client = object : HkClient {
        override val scope = "fixture"
        var response = ""
        var current = true
        var calls = 0
        override fun isCurrent() = current
        override fun execute(request: HkRequest): HkResponse {
            calls++
            val body = JsonParser.parseString(request.body!!.decodeToString()).asJsonObject
            assertEquals(setOf("version","media","request_id"),body.keySet())
            return HkResponse(200,response.toByteArray(),mapOf("Content-Type" to "application/json",
                "X-Request-ID" to UUID.randomUUID().toString()))
        }
    }

    private fun read(tags: String,spice: String,language: String = "en"): Receipt {
        client.response = """{"version":"MENU.1","truncated":true,"items":[
          {"id":"l0","kind":"dish","name_zh":"菜甲","name_en":"Example A","summary_zh":"","summary_en":"",
           "price_text":"¥38","contains":$tags,"spice":$spice},
          {"id":"l1","kind":"dish","name_zh":"菜甲","name_en":"Example A","summary_zh":"","summary_en":"",
           "price_text":"¥48/斤","contains":{},"spice":null},
          {"id":"l2","kind":"unclear","price_text":null}]}"""
        val photo = byteArrayOf(-1,-40,-1,0,0,0,-1,-39)
        return ToolCall.prepare(client,Form(Tool.Menu,language,emptyMap(),photo,100 to 100)).execute()
    }

    @Test fun sameNamedRowsKeepDistinctEvidenceAndPricesWithoutSendingChoices() {
        val diet = MenuDiet(client)
        diet.choose(client,MenuChoices(setOf(Food.NoSpicy,Food.Peanut,Food.Vegetarian)))
        for (language in listOf("zh","en")) {
            val cards = read("""{"peanut":"likely","soy":"possible","poultry":"likely"}""","2",language).report!!.cards
            val dishes = cards.mapNotNull { it.dish }
            assertEquals(2,dishes.size)
            assertNull(cards.last().dish)
            val (first,second) = dishes
            assertEquals(2,first.spice)
            assertEquals(LIKELY,first.contains["peanut"])
            assertEquals(POSSIBLE,first.contains["soy"])
            assertEquals(MAY_CONTAIN,first.dietFlag(Food.Peanut))
            assertEquals(CONFLICT,first.dietFlag(Food.NoSpicy))
            assertEquals(CONFLICT,first.dietFlag(Food.Vegetarian))
            assertEquals(UNVERIFIED,second.dietFlag(Food.Peanut))
            assertEquals(CHECK,second.dietFlag(Food.NoSpicy))
            val order = MenuOrder().adjust(first,1).adjust(second,1)
            assertEquals("38",order.subtotal!!.toPlainString())
            assertEquals(1,order.unpriced)
            val review = diet.review(client,order)!!
            diet.clear()
            assertNull(diet.confirm(client,order,review))
            diet.choose(client,MenuChoices(setOf(Food.NoAlcohol)))
            val face = diet.confirm(client,order,diet.review(client,order)!!)!!
            assertFalse(face.chinese.contains("花生"))
            assertFalse(face.chinese.contains("可能"))
        }
        assertEquals(2,client.calls)
    }

    @Test fun checkedBoundaryRejectsBadCertaintyUnknownIngredientAndMalformedSpice() {
        for (tags in listOf("""{"peanut":"safe"}""","""{"peanut":false}""","""{"unknown":"possible"}""",
            """{"soy":"likely","soy":"possible"}""","null","[]")) {
            assertEquals("invalid_response",read(tags,"null").error)
        }
        for (spice in listOf("4","-1","true","1.5","\"1\"")) {
            assertEquals("invalid_response",read("{}",spice).error)
        }
    }

    @Test fun spiceAndPreferenceRulesMirror105WithoutCertifyingHalalOrVegetarian() {
        for ((level,expected) in mapOf(null to CHECK,0 to UNVERIFIED,1 to CHECK,2 to CONFLICT,3 to CONFLICT))
            assertEquals(expected,Dish("菜",null,level).dietFlag(Food.NoSpicy))
        for ((food,ingredient) in mapOf(Food.NoPork to "pork",Food.NoBeef to "beef",Food.NoAlcohol to "alcohol")) {
            assertEquals(CONFLICT,Dish("菜",null,contains = mapOf(ingredient to LIKELY)).dietFlag(food))
            assertEquals(CHECK,Dish("菜",null,contains = mapOf(ingredient to POSSIBLE)).dietFlag(food))
        }
        fun dish(key: String) = Dish("菜",null,contains = mapOf(key to LIKELY))
        assertEquals(CHECK,dish("coriander").dietFlag(Food.NoCoriander))
        assertEquals(CONFLICT,dish("pork").dietFlag(Food.Halal))
        assertEquals(CHECK,dish("alcohol").dietFlag(Food.Halal))
        assertEquals(CHECK,dish("beef").dietFlag(Food.Halal))
        assertEquals(CHECK,dish("animal_broth").dietFlag(Food.Vegetarian))
        assertEquals(CONFLICT,dish("shellfish").dietFlag(Food.Vegetarian))
        assertEquals(CHECK,Dish("菜",null,contains = mapOf("lamb" to POSSIBLE)).dietFlag(Food.Vegetarian))
        assertEquals(CONFLICT,Dish("菜",null,contains = mapOf("beef" to POSSIBLE,"fish" to LIKELY))
            .dietFlag(Food.Vegetarian))
    }

    @Test fun bothConfidenceLevelsAlwaysGiveQualifiedAllergyWarnings() {
        val evidence = mapOf(Food.Peanut to "peanut",Food.Nuts to "tree_nut",Food.Shellfish to "shellfish",
            Food.Fish to "fish",Food.Egg to "egg",Food.Milk to "dairy",Food.Wheat to "gluten",Food.Soy to "soy",
            Food.Sesame to "sesame")
        for ((need,key) in evidence) for (certainty in MenuCertainty.entries) {
            val dish = Dish("菜",null,contains = mapOf(key to certainty))
            val flag = dish.dietFlag(need)
            assertEquals(MAY_CONTAIN,flag)
            assertTrue(dish.dietNotice(flag,listOf(need),true).contains("请向店员确认"))
            assertTrue(dish.dietNotice(flag,listOf(need),false).startsWith("May contain"))
        }
        val peanut = Dish("菜",null,contains = mapOf("peanut" to POSSIBLE))
        assertEquals(MAY_CONTAIN,peanut.dietFlag(Food.Nuts))
        assertTrue(peanut.dietNotice(MAY_CONTAIN,listOf(Food.Nuts),true).contains("花生"))
    }

    @Test fun neverUseNameOrMissingDataAsEvidence() {
        val dish = Dish("花生辣椒猪肉鱼虾",null)
        for (food in Food.entries) {
            val flag = dish.dietFlag(food)
            assertEquals(if (food == Food.NoSpicy) CHECK else UNVERIFIED,flag)
            for (zh in listOf(true,false)) {
                val text = dish.dietNotice(flag,listOf(food),zh)
                assertFalse(Regex("安全|无过敏原|allergen.free|safe",RegexOption.IGNORE_CASE).containsMatchIn(text))
                assertTrue(if (zh) text.contains("核实") else text.contains("Ask staff"))
            }
        }
    }

    @Test fun menuSpiceZeroToThreeAndUnknownDecodeAndLabelStrictly() {
        client.response = """{"version":"MENU.1","truncated":false,"items":[
          {"id":"l0","kind":"dish","name_zh":"清炒时蔬","name_en":"Stir-fried greens","summary_zh":"","summary_en":"","price_text":"¥18","contains":{},"spice":0},
          {"id":"l1","kind":"dish","name_zh":"葱爆牛肉","name_en":"Scallion beef","summary_zh":"","summary_en":"","price_text":"¥46","contains":{"beef":"likely","soy":"possible"},"spice":1},
          {"id":"l2","kind":"dish","name_zh":"麻婆豆腐","name_en":"Mapo tofu","summary_zh":"","summary_en":"","price_text":"¥28","contains":{"soy":"likely","pork":"possible"},"spice":2},
          {"id":"l3","kind":"dish","name_zh":"水煮肉片","name_en":"Sichuan chili pork","summary_zh":"","summary_en":"","price_text":"¥52","contains":{"pork":"likely","soy":"possible","sesame":"possible"},"spice":3},
          {"id":"l4","kind":"dish","name_zh":"番茄蛋汤","name_en":"Tomato egg soup","summary_zh":"","summary_en":"","price_text":"¥16","contains":{"egg":"likely"},"spice":null},
          {"id":"l5","kind":"unclear","price_text":null}]}"""
        val photo = byteArrayOf(-1,-40,-1,0,0,0,-1,-39)
        val receipt = ToolCall.prepare(client,Form(Tool.Menu,"zh",emptyMap(),photo,100 to 100)).execute()
        assertNull(receipt.error)
        val dishes = receipt.report!!.cards.mapNotNull { it.dish }
        assertEquals(listOf(0,1,2,3,null),dishes.map { it.spice })
        assertEquals(listOf(UNVERIFIED,CHECK,CONFLICT,CONFLICT,CHECK),dishes.map { it.dietFlag(Food.NoSpicy) })
        assertEquals("辣度：不辣（0/3）",dishes[0].spiceLabel(true))
        assertEquals("Spice: none (0/3)",dishes[0].spiceLabel(false))
        assertEquals("辣度：微辣（1/3）",dishes[1].spiceLabel(true))
        assertEquals("辣度：中辣（2/3）",dishes[2].spiceLabel(true))
        assertEquals("辣度：重辣（3/3）",dishes[3].spiceLabel(true))
        assertEquals("辣度：未知",dishes[4].spiceLabel(true))
        assertEquals("Spice: unknown",dishes[4].spiceLabel(false))
        for (dish in dishes) {
            val notice = dish.dietNotice(dish.dietFlag(Food.NoSpicy),listOf(Food.NoSpicy),true)
            assertFalse(Regex("安全|不含辣|无辣保证").containsMatchIn(notice))
        }
    }
}
