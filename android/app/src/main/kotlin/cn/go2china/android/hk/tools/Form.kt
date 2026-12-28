package cn.go2china.android.hk.tools

import cn.go2china.android.hk.tools.Field.*
import java.math.RoundingMode
import java.time.LocalDate
import java.time.ZoneId

internal fun today(): LocalDate = LocalDate.now(ZoneId.of("Asia/Shanghai"))

internal enum class Field(val zh: String, val en: String, val initial: String = "", vararg val options: String) {
    Amount("金额（只在本机换算）", "Amount (converted locally)", "100"),
    From("原币种", "From currency", "USD"), To("目标币种", "To currency", "CNY"),
    Source("原文语言", "Source language", "zh", "zh", "en"),
    Words("文字", "Text"), City("城市", "City"), Place("地点", "Place"),
    WeatherCity("城市", "City", "beijing", "beijing", "shanghai", "chengdu"),
    Forecast("天气类型", "Forecast", "current", "current", "hourly", "daily", "alerts"),
    Center("纬度,经度", "Latitude,longitude"), System("坐标系", "Coordinates", "WGS-84", "WGS-84", "GCJ-02"),
    Pickup("起点纬度,经度（高德 GCJ-02）", "Pickup lat,lng (GCJ-02)"),
    Drop("终点纬度,经度（高德 GCJ-02）", "Destination lat,lng (GCJ-02)"),
    Category("类别", "Category", "food", "food", "coffee", "sights", "shopping", "atm", "pharmacy", "toilet", "luggage", "community"),
    Radius("半径（米）", "Radius (m)", "1000", "500", "1000", "3000"),
    Station("车站编号，如 gz012", "Station ID, e.g. gz012"),
    MetroCity("城市拼音，如 guangzhou", "City ID, e.g. guangzhou"),
    Landmark("地标（可选）", "Landmark (optional)"),
    Day("日期 YYYY-MM-DD", "Date YYYY-MM-DD"), Checkout("离店 YYYY-MM-DD", "Check out YYYY-MM-DD"),
    Guests("人数", "Guests", "1"), Number("航班号", "Flight number"),
    Departure("出发机场三字码", "From airport (IATA)"), Arrival("到达机场三字码", "To airport (IATA)"),
    Start("出发城市拼音", "From city", "beijing"), End("到达城市拼音", "To city", "shanghai"),
    Modes("交通方式", "Modes", "rail", "rail", "flight", "both"),
    Period("火车出发时段", "Train departure", "morning", "morning", "midday", "evening");

    fun default() = when (this) {
        Day -> today().toString()
        Checkout -> today().plusDays(1).toString()
        else -> initial
    }
}

internal enum class Tool(val zh: String, val en: String, vararg val fields: Field) {
    Currency("汇率", "Currency", Amount, From, To),
    Translate("文字翻译", "Translate text", Source, Words),
    Speak("朗读", "Read aloud", Source, Words),
    Image("图片翻译", "Translate image", Source),
    Layout("分行图片翻译", "Image layout", Source),
    Speech("语音翻译", "Translate audio", Source),
    Menu("菜单解读", "Menu guide"),
    Weather("天气", "Weather", WeatherCity, Forecast),
    Nearby("附近", "Nearby", Center, System, Category, Radius),
    Reverse("查中文地址", "Chinese address", Center, System),
    Metro("地铁站周边", "Near a metro stop", MetroCity, Station, Category),
    TaxiSearch("打车地点", "Taxi places", City, Place),
    Estimate("打车估价", "Taxi estimate", Pickup, Drop),
    TaxiLink("滴滴链接", "DiDi link", Pickup, Drop),
    Hotel("查酒店", "Find hotels", City, Landmark, Day, Checkout, Guests),
    Roadbook("路书地点", "Place guide", City, Place),
    Transport("城际交通", "Intercity", Start, End, Day, Modes, Period),
    Flight("查航班号", "Flight status", Day, Number),
    Airports("按机场查航班", "Flights by airport", Day, Departure, Arrival);

    val usesPhoto get() = this == Menu || this == Image || this == Layout
}

internal class Form(
    val tool: Tool, rawLanguage: String, private val values: Map<Field, String>,
    val media: ByteArray? = null, val dimensions: Pair<Int, Int>? = null,
) {
    val language: String = cn.go2china.android.i18n.G2CLocale.normalize(rawLanguage).toLegacyBilingualWire()
    init { require(rawLanguage.isNotBlank()) }
    fun say(zh: String, en: String) = if (language == "zh") zh else en

    operator fun get(field: Field): String {
        val rawValue = values.getValue(field).trim()
        val value = if (field == Source && cn.go2china.android.i18n.G2CLocale.parseSupportedOrNull(rawValue) != null) {
            cn.go2china.android.i18n.G2CLocale.normalize(rawValue).toLegacyBilingualWire()
        } else {
            rawValue
        }
        if (field.options.isNotEmpty()) require(value in field.options)
        return value
    }

    fun publicName(field: Field, max: Int = 100) = this[field].checked(max).also { name ->
        require(name.none { it.isISOControl() || it in "\u061c\u200e\u200f\u2028\u2029" })
        require(!Regex("""@|https?://|\d{7}""", RegexOption.IGNORE_CASE).containsMatchIn(name))
    }

    fun date(field: Field) = this[field].also {
        require(it.matches(Regex("""[0-9]{4}-[0-9]{2}-[0-9]{2}""")) && LocalDate.parse(it).year > 0)
    }

    fun point(field: Field, precision: Int, system: String): com.google.gson.JsonObject {
        val fields = this[field].split(',', '，')
        require(fields.size == 2)
        fun component(index: Int, limit: Int) = fields[index].trim().also {
            require(it.matches(Regex("""-?[0-9]{1,3}(\.[0-9]{1,12})?""")))
        }.toBigDecimal().also {
            require(it.abs() <= limit.toBigDecimal())
        }.setScale(precision, RoundingMode.HALF_EVEN)
        return obj("lat" to component(0, 90), "lng" to component(1, 180), "coordinate_system" to system)
    }

    fun spec() = when (tool) {
        Tool.Currency -> currency()
        Tool.Weather -> weather()
        Tool.Translate, Tool.Speak, Tool.Speech, Tool.Image, Tool.Layout, Tool.Menu -> languageTool()
        Tool.TaxiSearch, Tool.Estimate, Tool.TaxiLink -> taxi()
        Tool.Nearby, Tool.Reverse, Tool.Metro -> nearby()
        Tool.Hotel -> hotel()
        Tool.Roadbook -> roadbook()
        Tool.Transport -> transport()
        Tool.Flight, Tool.Airports -> flights()
    }
}
