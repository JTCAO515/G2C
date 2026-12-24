package cn.go2china.android.hk.trips

import android.content.res.Resources
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.Typeface
import cn.go2china.android.R
import java.io.ByteArrayOutputStream
import java.io.IOException

private const val WIDTH = 1080
private const val STAMP_HEIGHT = 1350
private const val PANEL = 660

/** One bitmap supplies both the preview and the explicitly saved private PNG. */
internal class VisitPrint(val image: Bitmap, val stored: Boolean) {
    fun png(): ByteArray = ByteArrayOutputStream().use {
        if (!image.compress(Bitmap.CompressFormat.PNG, 100, it)) throw IOException()
        it.toByteArray()
    }

    companion object {
        fun open(bytes: ByteArray): VisitPrint {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            require(bounds.outMimeType == "image/png" && bounds.outWidth == WIDTH &&
                (bounds.outHeight == STAMP_HEIGHT || bounds.outHeight in PANEL * 3..PANEL * 5))
            return VisitPrint(BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: throw IOException(), true)
        }
    }
}

internal fun renderVisit(
    resources: Resources, recap: TripRecap, card: PrintedStamp?, zh: Boolean, demo: Boolean,
): VisitPrint {
    val panels = 3 + (if (recap.stamps.isEmpty()) 0 else 1) + (if (recap.publicPlaces.isEmpty()) 0 else 1)
    val image = Bitmap.createBitmap(WIDTH, if (card != null) STAMP_HEIGHT else panels * PANEL, Bitmap.Config.ARGB_8888)
    val canvas = Canvas(image)
    val ink = Color.rgb(53, 38, 55)
    val plum = Color.rgb(100, 41, 102)
    val seal = Color.rgb(166, 53, 42)
    val paint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    val lion = BitmapFactory.decodeResource(resources, R.drawable.tf105_lio_head) ?: throw IOException()
    canvas.drawColor(Color.rgb(254, 251, 246))

    fun line(text: String, y: Int, size: Int, color: Int = ink, x: Int = 76, max: Int = 928) {
        paint.color = color
        paint.typeface = if (size >= 64) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
        paint.textSize = size.toFloat()
        val width = paint.measureText(text)
        if (width > max) paint.textSize *= max / width
        canvas.drawText(text, x.toFloat(), y.toFloat(), paint)
    }

    fun impression(x: Int, y: Int) {
        canvas.save()
        canvas.rotate(-8f, x + 90f, y + 60f)
        paint.color = seal
        canvas.drawRoundRect(x.toFloat(), y.toFloat(), x + 180f, y + 120f, 16f, 16f, paint)
        line("到此", y + 82, 68, Color.WHITE, x + 22, 136)
        canvas.restore()
    }

    fun demoMark(y: Int) {
        if (demo) line("离线演示 · Offline demo", y, 34, seal, 592, 420)
    }

    if (card != null) {
        line(card.serial(zh), 120, 46, seal, max = 490)
        demoMark(120)
        line(card.headline, 284, 105)
        line(card.subtitle, 380, 42, plum)
        canvas.drawBitmap(lion, null, Rect(244, 436, 836, 1028), paint)
        impression(774, 926)
        line(card.date.toString().replace("-", " · "), 1160, 50)
        line(if (zh) "和 Lio 一起集章" else "Collected with Lio", 1252, 38, plum)
        line("Go2China", 1252, 38, plum, 796, 212)
    } else {
        fun panel(title: String) {
            paint.color = Color.rgb(226, 216, 224)
            canvas.drawRect(76f, 0f, 1004f, 2f, paint)
            line(title, 166, 68, plum)
            demoMark(74)
        }
        panel(if (zh) "这趟中国之行" else "Your China trip")
        line("${recap.start}  –  ${recap.end}", 294, 56)
        canvas.drawBitmap(lion, null, Rect(710, 318, 974, 582), paint)
        canvas.translate(0f, PANEL.toFloat())
        panel(if (zh) "这趟旅行的数字" else "The trip in numbers")
        line(recap.days(zh), 295, 50)
        line(recap.planLine(zh), 392, 50)
        line(recap.marksLine(zh), 489, 50)
        if (recap.publicPlaces.isNotEmpty()) {
            canvas.translate(0f, PANEL.toFloat())
            panel(if (zh) "你标记到过的地方" else "Places you marked as visited")
            recap.publicPlaces.take(4).forEachIndexed { index, place ->
                line(if (zh) place.zh else place.en, 258 + 80 * index, 42)
            }
            val more = recap.publicPlaces.size - 4
            if (more > 0) line(if (zh) "以及另外 $more 处" else "And $more more", 579, 40)
        }
        if (recap.stamps.isNotEmpty()) {
            canvas.translate(0f, PANEL.toFloat())
            panel(if (zh) "这趟集到的章" else "Stamps collected")
            val count = recap.stamps.size
            line(if (zh) "$count 枚章" else if (count == 1) "1 stamp" else "$count stamps", 345, 80)
            impression(740, 322)
        }
        canvas.translate(0f, PANEL.toFloat())
        panel(if (zh) "Lio 想说" else "A word from Lio")
        line(if (zh) "谢谢你带我一起走过这一程。" else "Thanks for sharing this trip with me.", 300, 48)
        canvas.drawBitmap(lion, null, Rect(794, 356, 974, 536), paint)
        line("Lio · Go2China", 550, 40, plum)
    }
    return VisitPrint(image, false)
}
