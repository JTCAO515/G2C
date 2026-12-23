package cn.go2china.android.hk.me

import android.content.res.Resources
import android.graphics.*
import cn.go2china.android.R
import java.io.IOException
import java.util.Locale

// Version 2, level M, generated offline with qrcode-terminal for the fixed TF105 website
// https://go2china.space. Each row is the 25 original modules, most significant bit first.
private val site = intArrayOf(
    0x1fd057f,0x1056c41,0x1748e5d,0x175ec5d,0x174425d,0x1040841,0x1fd557f,0x1f400,
    0x16e854b,0x1fa5122,0xd68460,0x1712ecc,0x14c4c57,0xfaa771,0xe65016,0x10b1631,
    0x276bff,0x19915,0x1fd7557,0x1059313,0x174b9fa,0x1751adf,0x175f9d6,0x1040014,0x1fd54bf
)

private fun Resources.bitmap(id: Int): Bitmap =
    BitmapFactory.decodeResource(this,id,BitmapFactory.Options().apply { inScaled = false })
        ?: throw IOException("Artwork unavailable")

private fun Canvas.cover(image: Bitmap, destination: RectF, paint: Paint) {
    val scale = maxOf(destination.width()/image.width,destination.height()/image.height)
    val w = image.width*scale/2
    val h = image.height*scale/2
    save()
    clipRect(destination)
    val x = destination.centerX()
    val y = destination.centerY()
    drawBitmap(image,null,RectF(x-w,y-h,x+w,y+h),paint)
    restore()
}

private fun Canvas.line(value: String,x: Float,y: Float,max: Float,size: Float,ink: Int,face: Typeface) {
    val p = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        typeface = face
        textSize = size
        color = ink
        if (measureText(value) > max) textSize *= max / measureText(value)
    }
    drawText(value,x,y,p)
}

internal fun renderPostcard(resources: Resources, key: PostcardKey): Bitmap {
    val city = stamps.first { it.id == key.city }
    val zh = key.language == "zh"
    val paper = 0xfffff0d4.toInt()
    val teal = 0xff054d4f.toInt()
    val serif = Typeface.create(Typeface.SERIF, Typeface.BOLD_ITALIC)
    val italic = Typeface.create(Typeface.SERIF, Typeface.ITALIC)
    val photo = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    val p = Paint(Paint.ANTI_ALIAS_FLAG)
    val image = Bitmap.createBitmap(1200,1040,Bitmap.Config.ARGB_8888)
    val art = resources.bitmap(city.art)
    val stamp = Bitmap.createBitmap(320,208,Bitmap.Config.ARGB_8888)
    with(Canvas(stamp)) {
        drawColor(Color.WHITE)
        p.xfermode = PorterDuffXfermode(PorterDuff.Mode.CLEAR)
        for (x in 8 until 320 step 16) for (y in listOf(0f,208f)) drawCircle(x.toFloat(),y,4.5f,p)
        for (y in 8 until 208 step 16) for (x in listOf(0f,320f)) drawCircle(x,y.toFloat(),4.5f,p)
        p.xfermode = null
        cover(art,RectF(16f,12f,304f,156f),photo)
        line(city.en.uppercase(Locale.ROOT),16f,185f,200f,22f,teal,Typeface.DEFAULT_BOLD)
        line(city.zh,235f,185f,70f,21f,0xffca3b1b.toInt(),Typeface.DEFAULT_BOLD)
    }
    with(Canvas(image)) {
        drawColor(paper)
        cover(if (city.cover == city.art) art else resources.bitmap(city.cover),RectF(0f,0f,1200f,660f),photo)
        save()
        rotate(-5f,1030f,124f)
        drawBitmap(stamp,null,RectF(898f,38f,1162f,210f),photo)
        restore()
        p.shader = LinearGradient(0f,396f,0f,660f,paper and 0xffffff,paper,Shader.TileMode.CLAMP)
        drawRect(0f,396f,1200f,660f,p)
        p.shader = null
        line(if (zh) "来自" else "Greetings from",54f,550f,1060f,74f,teal,serif)
        line(city.name(key.language),54f,650f,1060f,92f,teal,serif)
        line(if (zh) "一起去中国看看吧！" else "Let’s explore China together!",54f,730f,1080f,49f,Color.BLACK,italic)
        key.signature?.let { line(it,54f,795f,1080f,48f,Color.BLACK,italic) }
        p.color = 0x33533048
        drawRect(48f,836f,1152f,838f,p)
        drawRect(515f,890f,517f,974f,p)
        drawBitmap(resources.bitmap(R.drawable.tf105_lio_head),null,RectF(48f,879f,150f,981f),photo)
        line("Go2China",174f,951f,320f,56f,0xff472e45.toInt(),Typeface.DEFAULT_BOLD)
        line(if (zh) "邀请来源码" else "Invitation source",567f,894f,375f,30f,teal,Typeface.DEFAULT)
        line(key.source,567f,946f,380f,37f,teal,Typeface.create(Typeface.MONOSPACE,Typeface.BOLD))
        line(if (zh) "不提供内测资格" else "No beta access",567f,989f,375f,26f,teal,Typeface.DEFAULT)
        p.color = Color.WHITE
        drawRect(987f,850f,1152f,1015f,p)
        p.color = Color.BLACK
        site.forEachIndexed { row,bits ->
            for (col in 0..24) if (bits and (1 shl (24-col)) != 0) {
                val x = 1007f + 5*col
                val y = 870f + 5*row
                drawRect(x,y,x+5,y+5,p)
            }
        }
    }
    return image
}
