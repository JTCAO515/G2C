package cn.go2china.android

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import cn.go2china.android.hk.tools.*
import cn.go2china.android.hk.tools.Field.*
import java.io.ByteArrayOutputStream
import java.util.Base64

internal const val DEMO_CENTER = "39.900,116.410"
internal const val DEMO_FLIGHT = "ZZ6101"
internal val examplePhrases = linkedMapOf(
    "Hello" to "你好",
    "Thank you" to "谢谢",
    "Where is the nearest subway station?" to "最近的地铁站在哪里？",
    "Please take me to my hotel" to "请送我去酒店",
    "How much is it?" to "多少钱？",
    "Where is the bathroom?" to "洗手间在哪里？",
    "Walk straight, then turn left." to "直走，然后左转。",
)

internal enum class ExampleImage {
    Menu, MenuSpice, English, Chinese, Product, Reference;

    // Only a locally rendered example can seed the offline response matcher.
    @Volatile private var encoded: String? = null

    fun matches(media: String) = encoded == media

    internal fun preview(jpeg: ByteArray, bitmap: Bitmap?): Media {
        if (this != Product && this != Reference) encoded = Base64.getEncoder().encodeToString(jpeg)
        return Media(jpeg, 640 to 400, bitmap, example = true)
    }

    fun render(): Media {
        val bitmap = Bitmap.createBitmap(640, 400, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        canvas.drawColor(if (this == Reference) Color.rgb(217, 240, 236) else Color.rgb(252, 248, 238))
        val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            typeface = Typeface.DEFAULT_BOLD
            textSize = 25f
            color = Color.rgb(112, 63, 88)
        }
        canvas.drawText("G2C    /    SAMPLE     ·     离线示例", 40f, 54f, paint)
        canvas.drawLine(40f, 80f, 600f, 80f, paint)
        paint.color = Color.rgb(49, 45, 48)
        if (this == Product) {
            // EAN-13 control used by Toolkit105Test. The ordinary local scanner still has to decode the pixels.
            paint.textSize = 29f
            canvas.drawText("A    G2C   S8   CN   500 ml     ¥128", 45f, 134f, paint)
            val bars = "101" + "0001101" + "0100111" + "0101111" + "0111101" + "0001001" + "0110011" +
                "01010" + "1000010".repeat(3) + "1110100" + "1000010" + "1100110" + "101"
            for (i in bars.indices) if (bars[i] == '1') {
                val x = 82f + i * 5f
                canvas.drawRect(x, 162f, x + 5f, 329f, paint)
            }
            canvas.drawText("4006381333931   ·   蓝盖 / Blue lid", 60f, 369f, paint)
        } else if (this == Reference) {
            paint.color = Color.rgb(20, 90, 85)
            paint.textSize = 34f
            canvas.drawText("B    参考截图    /    Reference", 40f, 144f, paint)
            paint.textSize = 39f
            canvas.drawText("G2C    S8    CN    500 ml", 40f, 213f, paint)
            paint.textSize = 33f
            canvas.drawText("红盖  /  Red lid", 40f, 280f, paint)
            paint.textSize = 52f
            canvas.drawText("¥108.50", 40f, 355f, paint)
        } else if (this == Menu) {
            paint.textSize = 36f
            for ((index, item) in menuItems.withIndex()) {
                val baseline = 143f + 74f * index
                canvas.drawText(item.zh, 40f, baseline, paint)
                canvas.drawText(item.price, 452f, baseline, paint)
            }
            paint.textSize = 24f
            canvas.drawText("…    —    ?", 40f, 358f, paint)
        } else if (this == MenuSpice) {
            paint.textSize = 26f
            for ((index, item) in menuSpiceItems.withIndex()) {
                val baseline = 122f + 46f * index
                val tag = item.spice?.let { " [辣$it/3]" } ?: " [未知]"
                canvas.drawText(item.zh + tag, 40f, baseline, paint)
                canvas.drawText(item.price, 472f, baseline, paint)
            }
            paint.textSize = 22f
            canvas.drawText("…    —    ?", 40f, 368f, paint)
        } else {
            paint.textSize = 42f
            signLines.forEachIndexed { index, line ->
                canvas.drawText(if (this == English) line.second else line.first, 45f, 186f + 100f * index, paint)
            }
        }
        val out = ByteArrayOutputStream()
        check(bitmap.compress(Bitmap.CompressFormat.JPEG, 88, out))
        return preview(out.toByteArray(), bitmap)
    }
}

internal object ProbeToolSamples : ToolSamples {
    override fun shopLabel() = ExampleImage.Product.render()
    override fun shopReference() = ExampleImage.Reference.render()

    override fun photo(tool: Tool, source: String?): Media = when (tool) {
        Tool.Menu -> ExampleImage.Menu
        Tool.Image, Tool.Layout -> if (source == "zh") ExampleImage.Chinese else ExampleImage.English
        else -> error("This tool has no photo example")
    }.render()

    override fun extraPhotos(tool: Tool, source: String?, zh: Boolean): List<Pair<String, () -> Media>> =
        if (tool == Tool.Menu) listOf(
            (if (zh) "辣度 0–3 与未知示例" else "Spice 0–3 & unknown sample") to { ExampleImage.MenuSpice.render() },
        ) else emptyList()

    override fun choices(tool: Tool, source: String?, zh: Boolean, essentials: Boolean): List<ToolExample> {
        fun sample(cn: String, en: String, vararg fields: Pair<Field, String>) =
            ToolExample(if (zh) cn else en, fields.toMap())
        fun nearby(cn: String, en: String, kind: String) = sample(cn, en,
            Center to DEMO_CENTER, Field.System to "GCJ-02", Category to kind, Radius to "1000")
        fun route(cn: String, en: String, period: String) = sample(cn, en, Start to "beijing", End to "shanghai",
            Modes to "both", Period to period, Day to today().toString())
        return when (tool) {
            Tool.TaxiSearch -> listOf(sample("北京示例地点", "Beijing examples",
                City to "北京", Place to if (zh) "示例" else "demo"))
            Tool.Nearby -> if (essentials) listOf(nearby("药房", "Pharmacy", "pharmacy"),
                nearby("取款机", "ATM", "atm"), nearby("寄存 · 无结果", "Luggage · empty", "luggage"))
            else listOf(nearby("美食", "Food", "food"), nearby("咖啡 · 无结果", "Coffee · empty", "coffee"))
            Tool.Reverse -> listOf(sample("示例广场", "Sample square", Center to DEMO_CENTER, Field.System to "GCJ-02"))
            Tool.Translate -> examplePhrases.entries.map { (en, cn) ->
                val text = if (source == "zh") cn else en
                ToolExample(text, mapOf(Words to text))
            }
            Tool.Transport -> listOf(route("早上 · 火车和飞机", "Morning · Rail & flight", "morning"),
                route("中午 · 部分可查", "Midday · Partial", "midday"),
                route("晚上 · 无班次", "Evening · Empty", "evening"))
            Tool.Flight -> listOf(sample("演示航班", "Sample flight", Field.Number to DEMO_FLIGHT, Day to today().toString()),
                sample("无结果", "No matches", Field.Number to "ZZ6102", Day to today().toString()))
            Tool.Airports -> listOf(sample("北京 → 上海", "Beijing → Shanghai",
                Departure to "PEK", Arrival to "SHA", Day to today().toString()))
            else -> emptyList()
        }
    }
}
