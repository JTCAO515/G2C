package cn.go2china.android.hk.commerce

import cn.go2china.android.hk.lio.v4.AnswerBlockV2Identity
import cn.go2china.android.hk.trips.PublicShowCardSanitizer
import java.net.URI
import java.net.URISyntaxException
import java.net.URLDecoder
import java.net.URLEncoder
import java.text.Normalizer
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * Chrome Custom Tabs L1 External Commerce Attribution Router (ADR-0018 §2.5, §3, §4.1 / B110-6).
 *
 * Fail-closed security & commercial neutrality invariants (aligned with `knowledge/attractions/booking-rules.v1.json`,
 * `backend/cj_api/commerce/affiliate/links.py`, and iOS `LioAttractionBookingPartner.officialOnly`):
 * - Default `affiliateEnabled = false`: ALWAYS strips caller-supplied affiliate tracking parameters
 *   (case-insensitively) and NEVER appends affiliate IDs when disabled or partner ID unset.
 * - Strict HTTPS + default port (443) + explicit host allowlist per partner (blocks `http:`, `javascript:`,
 *   userinfo, non-443 ports, IP literals, excessive URL encoding, open redirects).
 * - ADR-0018 R11: All 30 official-exclusive attractions ALWAYS return their official booking URL with
 *   `officialOnly = true` and `affiliateActive = false` (zero ticket commission!), matched across
 *   `venueId`, `targetRef` (both `officialVenueTargetRef` and `placeRef`), `venueName`, and iteratively
 *   URL-decoded `destinationUrl` (hosts, URL prefixes, and 8-language alias keywords with NFKC/format-char/diacritic/quote/separator folding).
 * - Short/ambiguous names (`南博`/`国博`/`成博`/`粤博`/`豫博`/`湘博`/`鄂博`/`厦大`/`xmu`/`suzhou museum`/`nanjing museum`/`guangdong museum`/`雍和宫`)
 *   are matched strictly via `exactKeywords` (whole name or exact URL path/query token) to guarantee 0 false positives.
 * - Anonymous HMAC-SHA256 `sub_id` containing ZERO PII, rejecting non-opaque or PII-bearing session buckets.
 */
data class L1PartnerSpec(
    val partnerId: String,
    val displayName: String,
    val idParam: String,
    val subIdParam: String,
    val allowedHosts: Set<String>,
    val defaultUrl: String,
)

data class OfficialVenueUrlRule(
    val venueId: String,
    val placeId: String,
    val nameEn: String,
    val nameZh: String,
    val officialUrl: String,
    val keywords: List<String>,
    val officialHosts: Set<String> = emptySet(),
    val exactKeywords: List<String> = emptyList(),
    val officialUrlPrefixes: List<Pair<String, String>> = emptyList(),
)

data class L1AttributionConfig(
    val affiliateEnabled: Boolean = false,
    val partnerIds: Map<String, String> = emptyMap(),
    val subIdSecret: String? = null,
) {
    companion object {
        val FAIL_CLOSED_DEFAULT = L1AttributionConfig(affiliateEnabled = false)
    }
}

sealed interface L1LinkResolution {
    data class OpenCustomTab(
        val url: String,
        val host: String,
        val partnerId: String?,
        val officialOnly: Boolean,
        val affiliateActive: Boolean,
        val disclosureRequired: Boolean,
    ) : L1LinkResolution

    data class Blocked(val reason: String) : L1LinkResolution
}

class UnsafeDestinationException(message: String) : IllegalArgumentException(message)

object CustomTabsL1Router {
    private const val MAX_UNQUOTE_ROUNDS = 8
    private val PERCENT_ESCAPE_RE = Regex("%[0-9a-fA-F]{2}")
    private val SEPARATOR_FOLD_RE = Regex("[-_./+]+")
    private val OPAQUE_BUCKET_RE = Regex("^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    private val URL_TOKEN_SPLIT_RE = Regex("[/?&=#:]+")

    val PARTNER_SPECS: Map<String, L1PartnerSpec> = mapOf(
        "travelpayouts" to L1PartnerSpec("travelpayouts", "Travelpayouts", "marker", "sub_id", setOf("tp.media", "c121.travelpayouts.com", "travelpayouts.com", "www.travelpayouts.com"), "https://www.travelpayouts.com/"),
        "tripcom_flight" to L1PartnerSpec("tripcom_flight", "Trip.com Flights", "Allianceid", "SID", setOf("www.trip.com", "trip.com", "us.trip.com", "uk.trip.com"), "https://www.trip.com/flights/"),
        "tripcom_hotel" to L1PartnerSpec("tripcom_hotel", "Trip.com Hotels", "Allianceid", "SID", setOf("www.trip.com", "trip.com", "us.trip.com", "uk.trip.com"), "https://www.trip.com/hotels/"),
        "tripcom_train" to L1PartnerSpec("tripcom_train", "Trip.com Trains", "Allianceid", "SID", setOf("www.trip.com", "trip.com", "us.trip.com", "uk.trip.com"), "https://www.trip.com/trains/"),
        "tripcom_ticket" to L1PartnerSpec("tripcom_ticket", "Trip.com Tickets", "Allianceid", "SID", setOf("www.trip.com", "trip.com", "us.trip.com", "uk.trip.com"), "https://www.trip.com/things-to-do/"),
        "klook" to L1PartnerSpec("klook", "Klook", "aid", "sub_id", setOf("www.klook.com", "klook.com"), "https://www.klook.com/"),
        "viator" to L1PartnerSpec("viator", "Viator", "pid", "mcid", setOf("www.viator.com", "viator.com"), "https://www.viator.com/"),
        "12go" to L1PartnerSpec("12go", "12Go", "z", "sub_id", setOf("12go.asia", "www.12go.asia", "12go.com", "www.12go.com"), "https://12go.asia/en"),
        "wise" to L1PartnerSpec("wise", "Wise", "utm_source", "utm_content", setOf("wise.com", "www.wise.com"), "https://wise.com/"),
        "bounce" to L1PartnerSpec("bounce", "Bounce", "ref", "sub_id", setOf("usebounce.com", "www.usebounce.com", "bounce.com", "www.bounce.com"), "https://bounce.com/"),
    )

    /** Lowercase affiliate tracking parameter names stripped unconditionally (case-insensitive) on fail-closed / rebuild. */
    private val KNOWN_AFFILIATE_PARAMS_LOWER: Set<String> = buildSet {
        PARTNER_SPECS.values.forEach {
            add(it.idParam.lowercase())
            add(it.subIdParam.lowercase())
        }
        add("app_key")
        add("alliance_id")
    }

    /**
     * All 30 official-exclusive attractions aligned 1:1 with `knowledge/attractions/booking-rules.v1.json`,
     * iOS `LioAttractionBookingPartner.officialOnly`, and `AnswerBlockV2Identity` (including 8-language aliases).
     */
    val OFFICIAL_EXCLUSIVE_VENUES: List<OfficialVenueUrlRule> = listOf(
        OfficialVenueUrlRule(
            venueId = "beijing.palace-museum",
            placeId = "pl_bj_gugong",
            nameEn = "The Palace Museum",
            nameZh = "故宫博物院",
            officialUrl = "https://ticket.dpm.org.cn/",
            keywords = listOf(
                "故宫", "故宫博物院", "故宮博物院", "紫禁城",
                "the palace museum", "palace museum", "forbidden city", "palacemuseum", "forbiddencity",
                "故宮博物館", "紫禁城北京", "자금성", "고궁박물원", "고궁",
                "cite interdite", "musee du palais", "ciudad prohibida", "museo del palacio",
                "запретный город", "дворец гугун", "гугун",
                "verbotene stadt", "palastmuseum peking", "palastmuseum",
            ),
            officialHosts = setOf("dpm.org.cn", "ticket.dpm.org.cn", "www.dpm.org.cn"),
        ),
        OfficialVenueUrlRule(
            venueId = "beijing.national-museum",
            placeId = "pl_bj_guojia_bowuguan",
            nameEn = "National Museum of China",
            nameZh = "中国国家博物馆",
            officialUrl = "https://www.chnmuseum.cn/",
            keywords = listOf(
                "国家博物馆", "中国国家博物馆", "中國國家博物館",
                "national museum of china", "china national museum", "beijing national museum",
                "中国国家博物館", "중국국가박물관", "중국 국가박물관",
                "musee national de chine", "museo nacional de china",
                "национальный музей китая", "chinesisches nationalmuseum", "nationalmuseum chinas",
            ),
            officialHosts = setOf("chnmuseum.cn", "www.chnmuseum.cn", "pcticket.chnmuseum.cn"),
            exactKeywords = listOf("国博", "national museum", "the national museum"),
        ),
        OfficialVenueUrlRule(
            venueId = "beijing.mao-mausoleum",
            placeId = "pl_bj_maozhuxi_jiniantang",
            nameEn = "Chairman Mao Memorial Hall",
            nameZh = "毛主席纪念堂",
            officialUrl = "https://cpc.people.com.cn/GB/143527/143528/index.html",
            keywords = listOf(
                "毛主席纪念堂", "毛主席紀念堂", "毛泽东纪念堂", "毛主席纪念馆", "毛泽东纪念馆",
                "chairman mao memorial hall", "chairman mao memorial", "chairman mao mausoleum",
                "mao mausoleum", "mausoleum of mao zedong", "mao zedong memorial hall",
                "毛主席記念堂", "마오쩌둥 기념당", "모주석 기념당",
                "mausolee de mao zedong", "mausoleo de mao zedong",
                "мавзолей мао цзэдуна", "mausoleum mao zedongs",
            ),
            officialUrlPrefixes = listOf("cpc.people.com.cn" to "/gb/143527/143528"),
        ),
        OfficialVenueUrlRule(
            venueId = "beijing.tiananmen-rostrum",
            placeId = "pl_bj_tiananmen",
            nameEn = "Tian'anmen Rostrum",
            nameZh = "天安门城楼",
            officialUrl = "https://www.tiananmenchenglou.com/",
            keywords = listOf(
                "天安门城楼", "天安門城樓", "天安门楼",
                "tiananmen rostrum", "tian'anmen rostrum", "tiananmen gate tower", "tian'anmen gate tower",
                "天安門楼", "천안문 성루", "톈안먼 성루",
                "tribune de tiananmen", "tribune de tian'anmen", "tribuna de tiananmen",
                "трибуна тяньаньмэнь", "tiananmen-tor", "tribune am tiananmen",
            ),
            officialHosts = setOf("tiananmenchenglou.com", "www.tiananmenchenglou.com"),
        ),
        OfficialVenueUrlRule(
            venueId = "beijing.tiananmen-square",
            placeId = "pl_bj_tiananmen_guangchang",
            nameEn = "Tian'anmen Square",
            nameZh = "天安门广场",
            officialUrl = "https://english.beijing.gov.cn/latest/news/202409/t20240923_3903395.html",
            keywords = listOf(
                "天安门广场", "天安門廣場", "天安门",
                "tiananmen square", "tian'anmen square", "tiananmen", "tian'anmen",
                "天安門広場", "천안문 광장", "톈안먼 광장",
                "place tiananmen", "place tian'anmen", "plaza de tiananmen",
                "площадь тяньаньмэнь", "tiananmen-platz", "platz des himmlischen friedens",
            ),
            officialHosts = setOf("tamgw.beijing.gov.cn"),
            officialUrlPrefixes = listOf("english.beijing.gov.cn" to "/latest/news/202409/t20240923_3903395.html"),
        ),
        OfficialVenueUrlRule(
            venueId = "beijing.prince-gong-mansion",
            placeId = "pl_bj_gongwangfu",
            nameEn = "Prince Kung's Palace Museum",
            nameZh = "恭王府博物馆",
            officialUrl = "https://www.pgm.org.cn/",
            keywords = listOf(
                "恭王府", "恭王府博物馆", "恭王府博物館",
                "prince kung", "prince gong", "prince kung's palace museum", "prince kung's mansion",
                "prince gong's mansion", "prince gong mansion", "prince gong's mansion museum", "princegongmansion",
                "공왕부", "공왕부 박물관",
                "residence du prince gong", "palais du prince gong", "mansion del principe gong",
                "дворец князя гуна", "residenz des prinzen gong", "prinz-gong-palast",
            ),
            officialHosts = setOf("pgm.org.cn", "www.pgm.org.cn"),
        ),
        OfficialVenueUrlRule(
            venueId = "xian.shaanxi-history-museum",
            placeId = "pl_xa_shaanxi_lishi_bowuguan",
            nameEn = "Shaanxi History Museum",
            nameZh = "陕西历史博物馆",
            officialUrl = "https://www.sxhm.com/guide.html",
            keywords = listOf(
                "陕西历史博物馆本馆", "陕西历史博物馆小寨馆", "陕西历史博物馆", "陝西歷史博物館", "陕历博",
                "shaanxi history museum", "shaanxihistorymuseum",
                "陝西歴史博物館", "산시역사박물관", "섬서역사박물관",
                "musee d'histoire du shaanxi", "museo de historia de shaanxi",
                "исторический музей шэньси", "shaanxi-geschichtsmuseum", "geschichtsmuseum shaanxi",
            ),
            officialHosts = setOf("sxhm.com", "www.sxhm.com", "en.sxhm.com"),
        ),
        OfficialVenueUrlRule(
            venueId = "xian.beilin-museum",
            placeId = "pl_xa_beilin",
            nameEn = "Xi'an Beilin Museum",
            nameZh = "西安碑林博物馆",
            officialUrl = "https://www.beilin-museum.com/",
            keywords = listOf(
                "西安碑林", "西安碑林博物馆", "西安碑林博物館", "碑林博物馆", "碑林",
                "xi'an beilin museum", "xian beilin museum", "beilin museum", "beilinmuseum",
                "forest of stone steles", "forest of steles",
                "시안 비림박물관", "비림박물관",
                "musee de la foret de steles", "museo del bosque de estelas",
                "музей бэйлинь", "лес стел", "beilin-museum", "stelenwald-museum",
            ),
            officialHosts = setOf("beilin-museum.com", "www.beilin-museum.com", "pcticket.xablbwg.cn", "xablbwg.cn"),
        ),
        OfficialVenueUrlRule(
            venueId = "chengdu.museum",
            placeId = "pl_cd_chengdu_bowuguan",
            nameEn = "Chengdu Museum",
            nameZh = "成都博物馆",
            officialUrl = "https://www.cdmuseum.com/zhinan/",
            keywords = listOf(
                "成都博物馆", "成都博物館", "成都博物馆新馆", "成都市博物馆",
                "chengdu museum", "chengdumuseum", "chengdu-museum",
                "청두박물관", "청두 박물관",
                "musee de chengdu", "museo de chengdu", "музей чэнду",
            ),
            officialHosts = setOf("cdmuseum.com", "www.cdmuseum.com"),
            exactKeywords = listOf("成博"),
        ),
        OfficialVenueUrlRule(
            venueId = "shanghai.museum-east",
            placeId = "pl_sh_shangbo_dongguan",
            nameEn = "Shanghai Museum East",
            nameZh = "上海博物馆东馆",
            officialUrl = "https://reservation.shanghaimuseum.net/",
            keywords = listOf(
                "上海博物馆东馆", "上海博物館東館", "上博东馆", "上海博物馆(东馆)", "上博(东馆)",
                "shanghai museum east", "shanghai museum (east)", "shanghai museum east wing", "shanghaimuseumeast",
                "상하이박물관 동관", "상하이 박물관 동관",
                "musee de shanghai est", "museo de shanghai este",
                "шанхайский музей восточный корпус", "shanghai-museum ost",
            ),
            officialHosts = setOf("reservation.shanghaimuseum.net", "shanghaimuseum.net"),
            officialUrlPrefixes = listOf(
                "shanghaimuseum.cn" to "/mu/frontend/pg/service/visit-east",
                "www.shanghaimuseum.cn" to "/mu/frontend/pg/service/visit-east",
            ),
        ),
        OfficialVenueUrlRule(
            venueId = "suzhou.suzhou-museum-main",
            placeId = "pl_su_suzhou_bowuguan",
            nameEn = "Suzhou Museum (Main Branch)",
            nameZh = "苏州博物馆本馆",
            officialUrl = "https://www.szmuseum.com/News/Index/OpenGuide",
            keywords = listOf(
                "苏州博物馆本馆", "蘇州博物館本館", "苏博本馆",
                "suzhou museum (main branch)", "suzhou museum main branch", "suzhou museum main", "i.m. pei museum",
                "쑤저우박물관 본관", "쑤저우 박물관 본관",
                "musee de suzhou", "museo de suzhou", "музей сучжоу",
            ),
            exactKeywords = listOf("苏州博物馆", "suzhou museum", "suzhou-museum"),
            officialUrlPrefixes = listOf(
                "szmuseum.com" to "/news/index/openguide",
                "www.szmuseum.com" to "/news/index/openguide",
            ),
        ),
        OfficialVenueUrlRule(
            venueId = "deyang.sanxingdui-museum",
            placeId = "pl_dy_sanxingdui",
            nameEn = "Sanxingdui Museum",
            nameZh = "三星堆博物馆",
            officialUrl = "https://www.sxd.cn/SocialEducation?type=203",
            keywords = listOf(
                "三星堆博物馆", "三星堆博物館", "广汉三星堆博物馆", "三星堆",
                "sanxingdui museum", "sanxingdui",
                "삼성퇴박물관", "삼성퇴 박물관",
                "musee de sanxingdui", "museo de sanxingdui", "музей саньсиндуй", "sanxingdui-museum",
            ),
            officialHosts = setOf("sxd.cn", "www.sxd.cn"),
        ),
        OfficialVenueUrlRule(
            venueId = "nanjing.nanjing-museum",
            placeId = "pl_nj_nanjing_bowuyuan",
            nameEn = "Nanjing Museum",
            nameZh = "南京博物院",
            officialUrl = "https://www.njmuseum.com/",
            keywords = listOf(
                "南京博物院",
                "난징박물원", "난징 박물원",
                "musee de nankin", "museo de nankin", "нанкинский музей",
            ),
            officialHosts = setOf("njmuseum.com", "www.njmuseum.com"),
            exactKeywords = listOf("南博", "nanjing museum", "nanjing-museum", "nanjingmuseum"),
        ),
        OfficialVenueUrlRule(
            venueId = "nanjing.sun-yat-sen-mausoleum",
            placeId = "pl_nj_zhongshanling",
            nameEn = "Sun Yat-sen Mausoleum",
            nameZh = "南京中山陵",
            officialUrl = "https://zschina.nanjing.gov.cn/zszx/dtxx/202506/t20250626_5593899.html",
            keywords = listOf(
                "南京中山陵", "中山陵陵寝", "中山陵",
                "sun yat-sen mausoleum", "sun yatsen mausoleum", "dr. sun yat-sen's mausoleum",
                "중산릉", "난징 중산릉",
                "mausolee de sun yat-sen", "mausoleo de sun yat-sen",
                "мавзолей сунь ятсена", "sun-yat-sen-mausoleum",
            ),
            officialUrlPrefixes = listOf("zschina.nanjing.gov.cn" to "/zszx/dtxx/202506/t20250626_5593899.html"),
        ),
        OfficialVenueUrlRule(
            venueId = "nanjing.nanjing-massacre-memorial",
            placeId = "pl_nj_yunan_tongbao_jinianguan",
            nameEn = "Memorial Hall of the Victims in Nanjing Massacre",
            nameZh = "侵华日军南京大屠杀遇难同胞纪念馆",
            officialUrl = "https://www.19371213.com.cn/",
            keywords = listOf(
                "侵华日军南京大屠杀遇难同胞纪念馆", "南京大屠杀遇难同胞纪念馆", "江东门纪念馆",
                "memorial hall of the victims in nanjing massacre", "nanjing massacre memorial",
                "南京大虐殺紀念館", "난징대학살기념관", "난징 대학살 기념관",
                "memorial du massacre de nankin", "memorial de la masacre de nankin",
                "мемориал жертв нанкинской резни", "nanjing-massaker-gedenkstatte",
            ),
            officialHosts = setOf("19371213.com.cn", "www.19371213.com.cn"),
        ),
        OfficialVenueUrlRule(
            venueId = "xiamen.gulangyu-ferry",
            placeId = "pl_xm_gulangyu_ferry",
            nameEn = "Gulangyu Island Official Tourist Ferry (Xiamen Ferry)",
            nameZh = "鼓浪屿轮渡游客航线（厦门轮渡有限公司）",
            officialUrl = "https://www.xmferry.com/wybm/wshlk/wlgpp/index.htm",
            keywords = listOf(
                "鼓浪屿轮渡", "鼓浪屿船票", "厦门轮渡", "屿见厦门轮渡", "鼓浪嶼輪渡",
                "gulangyu ferry", "kulangsu ferry", "xiamen ferry", "gulangyu island official tourist ferry",
                "コロンス島フェリー", "구랑위 페리", "구랑위 여객선",
                "ferry de gulangyu", "ferri de gulangyu", "паром на гуланъюй", "gulangyu-fahre",
            ),
            officialHosts = setOf("xmferry.com", "www.xmferry.com"),
        ),
        OfficialVenueUrlRule(
            venueId = "xiamen.xiamen-university",
            placeId = "pl_xm_xiamen_daxue",
            nameEn = "Xiamen University (Siming Campus)",
            nameZh = "厦门大学思明校区",
            officialUrl = "https://baowei.xmu.edu.cn/info/1003/1005.htm",
            keywords = listOf(
                "厦门大学思明校区", "厦门大学", "廈門大學",
                "xiamen university", "xiamen university (siming campus)",
                "アモイ大学", "샤먼대학", "샤먼 대학교",
                "universite de xiamen", "universidad de xiamen", "сямэньский университет", "universitat xiamen",
            ),
            officialHosts = setOf("baowei.xmu.edu.cn"),
            exactKeywords = listOf("厦大", "xmu"),
        ),
        OfficialVenueUrlRule(
            venueId = "hangzhou.lingyin-feilaifeng",
            placeId = "pl_hz_lingyin_feilaifeng",
            nameEn = "Lingyin Temple & Feilai Peak Scenic Area",
            nameZh = "杭州灵隐飞来峰景区（含灵隐寺）",
            officialUrl = "https://www.hzzx.gov.cn/cshz/content/2025-11/20/content_9127903.htm",
            keywords = listOf(
                "杭州灵隐飞来峰景区", "灵隐飞来峰景区", "灵隐寺", "靈隱寺", "飞来峰",
                "lingyin temple", "feilai peak", "lingyin feilaifeng", "lingyin temple & feilai peak",
                "霊隠寺", "링인사", "영은사",
                "temple lingyin", "templo lingyin", "храм линьинь", "lingyin-tempel",
            ),
            officialUrlPrefixes = listOf("www.hzzx.gov.cn" to "/cshz/content/2025-11/20/content_9127903.htm"),
        ),
        OfficialVenueUrlRule(
            venueId = "hangzhou.liangzhu-archaeological-ruins",
            placeId = "pl_hz_liangzhu_yizhi",
            nameEn = "Archaeological Ruins of Liangzhu City",
            nameZh = "良渚古城遗址公园",
            officialUrl = "https://www.lzmuseum.cn/ZuiXinGongGao/2024934396935.html",
            keywords = listOf(
                "良渚古城遗址公园", "良渚遗址公园", "良渚古城",
                "archaeological ruins of liangzhu city", "liangzhu ruins", "liangzhu ancient city",
                "良渚古城遺跡", "량주 고성 유적", "량주 유적지",
                "ruines de liangzhu", "ruinas de liangzhu", "руины лянчжу", "liangzhu-ruinen",
            ),
            officialHosts = setOf("lzmuseum.cn", "www.lzmuseum.cn"),
        ),
        OfficialVenueUrlRule(
            venueId = "hangzhou.zhejiang-provincial-museum",
            placeId = "pl_hz_zhejiang_bowuguan",
            nameEn = "Zhejiang Provincial Museum (Zhijiang Branch)",
            nameZh = "浙江省博物馆之江馆区",
            officialUrl = "https://www.zjmuseum.com.cn/cn/",
            keywords = listOf(
                "浙江省博物馆之江馆区", "浙博之江馆", "浙江省博物馆", "浙江省博物館",
                "zhejiang provincial museum", "zhejiang museum", "zhejiang provincial museum (zhijiang branch)",
                "저장성박물관", "저장성 박물관",
                "musee provincial du zhejiang", "museo provincial de zhejiang",
                "музей провинции чжэцзян", "provinzmuseum zhejiang",
            ),
            officialHosts = setOf("zjmuseum.com.cn", "www.zjmuseum.com.cn"),
        ),
        OfficialVenueUrlRule(
            venueId = "wuhan.hubei-provincial-museum",
            placeId = "pl_wh_hubei_bowuguan",
            nameEn = "Hubei Provincial Museum",
            nameZh = "湖北省博物馆",
            officialUrl = "https://pcticket.hbww.org.cn/",
            keywords = listOf(
                "湖北省博物馆", "湖北省博物館", "湖北省博",
                "hubei provincial museum", "hubei museum",
                "후베이성박물관", "후베이성 박물관",
                "musee provincial du hubei", "museo provincial de hubei",
                "музей провинции хубэй", "provinzmuseum hubei",
            ),
            officialHosts = setOf("hbww.org.cn", "www.hbww.org.cn", "pcticket.hbww.org.cn"),
            exactKeywords = listOf("鄂博"),
        ),
        OfficialVenueUrlRule(
            venueId = "changsha.hunan-museum",
            placeId = "pl_cs_hunan_bowuyuan",
            nameEn = "Hunan Museum",
            nameZh = "湖南博物院",
            officialUrl = "https://yuyues.hnmuseum.com/w/home",
            keywords = listOf(
                "湖南博物院", "湖南省博物馆", "湖南省博物館", "马王堆博物馆",
                "hunan museum", "hunan provincial museum", "mawangdui museum",
                "후난박물원", "후난성 박물관",
                "musee du hunan", "museo de hunan", "музей хунани", "hunan-museum",
            ),
            officialHosts = setOf("hnmuseum.com", "www.hnmuseum.com", "yuyues.hnmuseum.com"),
            exactKeywords = listOf("湘博"),
        ),
        OfficialVenueUrlRule(
            venueId = "dunhuang.mogao-caves",
            placeId = "pl_dh_mogaoku",
            nameEn = "Mogao Caves (Dunhuang)",
            nameZh = "敦煌莫高窟",
            officialUrl = "https://www.mgk.org.cn/",
            keywords = listOf(
                "敦煌莫高窟", "莫高窟", "千佛洞",
                "mogao caves", "mogao grottoes", "mogao caves (dunhuang)", "dunhuang caves",
                "막고굴", "둔황 막고굴",
                "grottes de mogao", "cuevas de mogao", "пещеры могао", "mogao-grotten",
            ),
            officialHosts = setOf("mgk.org.cn", "www.mgk.org.cn"),
        ),
        OfficialVenueUrlRule(
            venueId = "lhasa.potala-palace",
            placeId = "pl_ls_budalagong",
            nameEn = "Potala Palace",
            nameZh = "拉萨布达拉宫",
            officialUrl = "https://www.xizang.gov.cn/zwgk/xxfb/gsgg_428/201902/t20190223_61151.html",
            keywords = listOf(
                "拉萨布达拉宫", "布达拉宫", "布達拉宮",
                "potala palace", "potalapalace",
                "ポタラ宮", "포탈라궁", "포탈라 궁",
                "palais du potala", "palacio de potala", "дворец потала", "potala-palast",
            ),
            officialUrlPrefixes = listOf("www.xizang.gov.cn" to "/zwgk/xxfb/gsgg_428/201902/t20190223_61151.html"),
        ),
        OfficialVenueUrlRule(
            venueId = "beijing.lama-temple",
            placeId = "pl_bj_yonghegong",
            nameEn = "Lama Temple (Yonghegong)",
            nameZh = "北京雍和宫",
            officialUrl = "https://english.beijing.gov.cn/latest/news/202201/t20220106_2584077.html",
            keywords = listOf(
                "北京雍和宫", "北京雍和宮",
                "lama temple", "yonghe temple", "yonghegong", "lama temple (yonghegong)",
                "라마사원", "융허궁",
                "temple des lamas", "templo de los lamas", "храм юнхэгун", "lamatempel",
            ),
            exactKeywords = listOf("雍和宫", "雍和宮"),
            officialUrlPrefixes = listOf("english.beijing.gov.cn" to "/latest/news/202201/t20220106_2584077.html"),
        ),
        OfficialVenueUrlRule(
            venueId = "shanghai.astronomy-museum",
            placeId = "pl_sh_tianwenguan",
            nameEn = "Shanghai Astronomy Museum",
            nameZh = "上海天文馆",
            officialUrl = "https://www.sstm-sam.org.cn/",
            keywords = listOf(
                "上海天文馆", "上海天文館", "上海科技馆分馆天文馆", "临港天文馆",
                "shanghai astronomy museum", "shanghai planetarium",
                "상하이천문관", "상하이 천문관",
                "musee d'astronomie de shanghai", "museo de astronomia de shanghai",
                "шанхайский музей астрономии", "astronomie-museum shanghai",
            ),
            officialHosts = setOf("sstm-sam.org.cn", "www.sstm-sam.org.cn"),
        ),
        OfficialVenueUrlRule(
            venueId = "guangzhou.guangdong-museum",
            placeId = "pl_gz_guangdong_bowuguan",
            nameEn = "Guangdong Museum",
            nameZh = "广东省博物馆",
            officialUrl = "https://www.gdmuseum.com/col843/list",
            keywords = listOf(
                "广东省博物馆", "廣東省博物館", "广东博物馆",
                "guangdong provincial museum",
                "広東省博物館", "광둥성박물관", "광둥성 박물관",
                "musee du guangdong", "museo de guangdong", "музей гуандуна",
            ),
            officialHosts = setOf("gdmuseum.com", "www.gdmuseum.com"),
            exactKeywords = listOf("粤博", "guangdong museum", "guangdong-museum"),
        ),
        OfficialVenueUrlRule(
            venueId = "zhengzhou.henan-museum",
            placeId = "pl_zz_henan_bowuyuan",
            nameEn = "Henan Museum",
            nameZh = "河南博物院",
            officialUrl = "https://www.chnmus.net/ch/service/index.html",
            keywords = listOf(
                "河南博物院", "河南省博物馆", "河南省博物館",
                "henan museum", "henan provincial museum",
                "허난박물원", "허난성 박물관",
                "musee du henan", "museo de henan", "музей хэнани", "henan-museum",
            ),
            officialHosts = setOf("chnmus.net", "www.chnmus.net"),
            exactKeywords = listOf("豫博"),
        ),
        OfficialVenueUrlRule(
            venueId = "lijiang.jade-dragon-snow-mountain-cableway",
            placeId = "pl_lj_yulong_xueshan_suodao",
            nameEn = "Jade Dragon Snow Mountain Glacier Park Cableway",
            nameZh = "丽江玉龙雪山冰川公园大索道",
            officialUrl = "https://www.lijiang.cn/article/133126.html",
            keywords = listOf(
                "丽江玉龙雪山冰川公园大索道", "玉龙雪山冰川公园大索道", "玉龙雪山大索道", "冰川公园索道", "玉龍雪山大索道",
                "jade dragon snow mountain glacier park cableway", "jade dragon snow mountain cableway",
                "yulong snow mountain cableway", "glacier park cableway",
                "玉龍雪山ロープウェイ", "위룽설산 케이블카", "옥룡설산 케이블카",
                "telepherique de la montagne enneigee du dragon de jade",
                "teleferico de la montana nevada del dragon de jade",
                "канатная дорога нефритового дракона", "jadedrachen-schneeberg-seilbahn",
            ),
            officialUrlPrefixes = listOf("www.lijiang.cn" to "/article/133126.html"),
        ),
        OfficialVenueUrlRule(
            venueId = "chongqing.three-gorges-museum",
            placeId = "pl_cq_sanxia_bowuguan",
            nameEn = "Chongqing China Three Gorges Museum",
            nameZh = "重庆中国三峡博物馆",
            officialUrl = "https://www.3gmuseum.cn/",
            keywords = listOf(
                "重庆中国三峡博物馆", "重慶中國三峽博物館", "三峡博物馆", "重庆博物馆",
                "chongqing china three gorges museum", "three gorges museum", "chongqing museum",
                "重慶中国三峡博物館", "충칭 삼협박물관", "삼협박물관",
                "musee des trois gorges", "museo de las tres gargantas",
                "музей трех ущелий", "drei-schluchten-museum",
            ),
            officialHosts = setOf("3gmuseum.cn", "www.3gmuseum.cn"),
        ),
    )

    private fun normalizeMatchText(raw: String?): String {
        if (raw.isNullOrBlank()) return ""
        val nfkc = Normalizer.normalize(raw, Normalizer.Form.NFKC)
        val sb = StringBuilder(nfkc.length)
        for (ch in nfkc) {
            // Strip ALL Unicode Format characters (Cf: \u200B..\u200F, \uFEFF, \u00AD, BiDi controls, etc.)
            // to block zero-width/soft-hyphen bypasses such as "故\u200B宫" or "Palace\u200BMuseum".
            if (Character.getType(ch).toByte() == Character.FORMAT) continue
            when {
                ch in setOf('\u2018', '\u2019', '\u02BC', '\uFF07', '`') -> sb.append('\'')
                ch in '\u00C0'..'\u024F' || ch in '\u1E00'..'\u1EFF' -> {
                    val decomposed = Normalizer.normalize(ch.toString(), Normalizer.Form.NFD)
                    for (d in decomposed) {
                        if (Character.getType(d).toByte() != Character.NON_SPACING_MARK) sb.append(d)
                    }
                }
                else -> sb.append(ch)
            }
        }
        return sb.toString().lowercase().trim().replace(Regex("\\s+"), " ")
    }

    private fun foldSeparators(value: String): String =
        SEPARATOR_FOLD_RE.replace(value, " ").trim().replace(Regex("\\s+"), " ")

    private fun decodeToFixedPoint(raw: String): String {
        var current = raw
        for (i in 0 until MAX_UNQUOTE_ROUNDS) {
            val decoded = try {
                URLDecoder.decode(current, "UTF-8")
            } catch (_: IllegalArgumentException) {
                throw UnsafeDestinationException("malformed percent-encoding in destination URL")
            }
            if (decoded == current) return current
            current = decoded
        }
        if (PERCENT_ESCAPE_RE.containsMatchIn(current)) {
            throw UnsafeDestinationException("excessively encoded destination URL rejected")
        }
        return current
    }

    private fun hostMatchesText(text: String, host: String): Boolean {
        val pattern = Regex("(?<![a-z0-9-])${Regex.escape(host)}(?![a-z0-9-]|(?:\\.[a-z0-9]))")
        return pattern.containsMatchIn(text)
    }

    fun matchOfficialExclusive(
        venueId: String? = null,
        venueName: String? = null,
        targetRef: String? = null,
        destinationUrl: String? = null,
    ): OfficialVenueUrlRule? {
        val normVid = normalizeMatchText(venueId)
        val normVname = normalizeMatchText(venueName)
        val foldedVname = foldSeparators(normVname)

        var parsedHost = ""
        var parsedPath = ""
        var decodedTarget = ""
        var foldedTarget = ""
        var urlTokens: Set<String> = emptySet()
        if (!destinationUrl.isNullOrBlank()) {
            val parsed = try {
                URI(destinationUrl.trim())
            } catch (_: URISyntaxException) {
                throw UnsafeDestinationException("malformed destination URL")
            }
            parsedHost = parsed.host?.lowercase().orEmpty()
            parsedPath = parsed.rawPath?.lowercase().orEmpty()
            val rawParts = listOfNotNull(parsed.rawPath, parsed.rawQuery, parsed.rawFragment).joinToString(" ")
            val decodedRaw = decodeToFixedPoint(rawParts)
            decodedTarget = normalizeMatchText(decodedRaw)
            foldedTarget = foldSeparators(decodedTarget)
            urlTokens = URL_TOKEN_SPLIT_RE.split(decodedRaw)
                .mapNotNull { seg ->
                    val ns = normalizeMatchText(seg)
                    if (ns.isEmpty()) null else listOf(ns, foldSeparators(ns))
                }
                .flatten()
                .toSet()
        }

        for (rule in OFFICIAL_EXCLUSIVE_VENUES) {
            if (normVid.isNotEmpty() && normVid == rule.venueId) return rule
            if (!targetRef.isNullOrBlank()) {
                val cleanRef = targetRef.trim().lowercase()
                if (cleanRef == AnswerBlockV2Identity.officialVenueTargetRef(rule.venueId) ||
                    cleanRef == AnswerBlockV2Identity.placeRef(rule.placeId)
                ) {
                    return rule
                }
            }
            for (officialHost in rule.officialHosts) {
                if (parsedHost.isNotEmpty() && (parsedHost == officialHost || parsedHost.endsWith(".$officialHost"))) {
                    return rule
                }
                if (decodedTarget.isNotEmpty() && hostMatchesText(decodedTarget, officialHost)) {
                    return rule
                }
            }
            for ((prefixHost, prefixPath) in rule.officialUrlPrefixes) {
                val lowerHost = prefixHost.lowercase()
                val lowerPath = prefixPath.lowercase()
                if (parsedHost == lowerHost && parsedPath.startsWith(lowerPath)) {
                    return rule
                }
                if (decodedTarget.isNotEmpty() && "$lowerHost$lowerPath" in decodedTarget) {
                    return rule
                }
            }
            for (exactKw in rule.exactKeywords) {
                val normExact = normalizeMatchText(exactKw)
                val foldedExact = foldSeparators(normExact)
                if (normVname.isNotEmpty() && (normVname == normExact || foldedVname == foldedExact)) {
                    return rule
                }
                if (urlTokens.isNotEmpty() && (normExact in urlTokens || foldedExact in urlTokens)) {
                    return rule
                }
            }
            for (kw in rule.keywords) {
                val normKw = normalizeMatchText(kw)
                val foldedKw = foldSeparators(normKw)
                if (normVname.isNotEmpty() && (normKw in normVname || (foldedKw.isNotEmpty() && foldedKw in foldedVname))) {
                    return rule
                }
                if (decodedTarget.isNotEmpty() && (
                        normKw in decodedTarget ||
                            normKw.replace(' ', '-') in decodedTarget ||
                            (foldedKw.isNotEmpty() && foldedKw in foldedTarget)
                        )
                ) {
                    return rule
                }
            }
        }
        return null
    }

    fun isValidOpaqueSessionBucket(bucket: String): Boolean =
        OPAQUE_BUCKET_RE.matches(bucket) && !PublicShowCardSanitizer.containsPrivateLeak(bucket)

    /** Generates an anonymous, zero-PII HMAC-SHA256 `sub_id` (16 lowercase hex bytes = 32 chars). */
    fun anonymousSubId(opaqueSessionBucket: String, partnerId: String, secret: String): String {
        require(opaqueSessionBucket.isNotBlank() && secret.isNotBlank()) {
            "opaqueSessionBucket and secret must not be blank"
        }
        require(isValidOpaqueSessionBucket(opaqueSessionBucket)) {
            "opaqueSessionBucket must be an opaque ASCII token containing zero PII"
        }
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(secret.toByteArray(Charsets.UTF_8), "HmacSHA256"))
        val digest = mac.doFinal("g2c:l1:$partnerId:$opaqueSessionBucket".toByteArray(Charsets.UTF_8))
        return digest.take(16).joinToString("") { "%02x".format(it) }
    }

    fun resolve(
        partnerId: String,
        destinationUrl: String? = null,
        venueId: String? = null,
        venueName: String? = null,
        targetRef: String? = null,
        opaqueSessionBucket: String? = null,
        config: L1AttributionConfig = L1AttributionConfig.FAIL_CLOSED_DEFAULT,
    ): L1LinkResolution {
        // 1. ADR-0018 R11: All 30 official-exclusive venues NEVER receive partner/affiliate links.
        val official = try {
            matchOfficialExclusive(
                venueId = venueId,
                venueName = venueName,
                targetRef = targetRef,
                destinationUrl = destinationUrl,
            )
        } catch (_: UnsafeDestinationException) {
            return L1LinkResolution.Blocked("unsafe_destination_url")
        }
        if (official != null) {
            val officialUri = parseSafeHttpsUri(official.officialUrl)
                ?: return L1LinkResolution.Blocked("invalid_official_url")
            return L1LinkResolution.OpenCustomTab(
                url = official.officialUrl,
                host = officialUri.host.lowercase(),
                partnerId = null,
                officialOnly = true,
                affiliateActive = false,
                disclosureRequired = false,
            )
        }

        // 2. Partner lookup & strict HTTPS + default port (443) + allowlist host check.
        val spec = PARTNER_SPECS[partnerId] ?: return L1LinkResolution.Blocked("unknown_partner")
        val targetUrl = destinationUrl?.trim()?.takeIf { it.isNotEmpty() } ?: spec.defaultUrl
        val uri = parseSafeHttpsUri(targetUrl) ?: return L1LinkResolution.Blocked("unsafe_destination_url")
        val host = uri.host.lowercase()
        if (host !in spec.allowedHosts) {
            return L1LinkResolution.Blocked("host_not_allowlisted")
        }

        // 3. Unconditionally strip any incoming affiliate tracking params (case-insensitive) regardless of flag state.
        val strippedParams = mutableListOf<Pair<String, String>>()
        if (!uri.rawQuery.isNullOrEmpty()) {
            uri.rawQuery.split('&').forEach { pair ->
                if (pair.isEmpty()) return@forEach
                val eq = pair.indexOf('=')
                val key = if (eq >= 0) pair.substring(0, eq) else pair
                val value = if (eq >= 0) pair.substring(eq + 1) else ""
                if (key.lowercase() !in KNOWN_AFFILIATE_PARAMS_LOWER) {
                    strippedParams += key to value
                }
            }
        }
        val baseWithoutQuery = targetUrl.substringBefore('?').substringBefore('#')
        val cleanQuery = strippedParams.joinToString("&") { (k, v) -> if (v.isEmpty()) k else "$k=$v" }
        val plainUrl = if (cleanQuery.isEmpty()) baseWithoutQuery else "$baseWithoutQuery?$cleanQuery"

        // 4. Fail-closed attribution: emit plain stripped public URL unless explicitly enabled AND partner ID is configured.
        val configuredId = config.partnerIds[partnerId]?.trim()?.takeIf { it.isNotEmpty() }
        if (!config.affiliateEnabled || configuredId == null) {
            return L1LinkResolution.OpenCustomTab(
                url = plainUrl,
                host = host,
                partnerId = spec.partnerId,
                officialOnly = false,
                affiliateActive = false,
                disclosureRequired = true,
            )
        }

        val finalParams = strippedParams.toMutableList()
        finalParams += spec.idParam to URLEncoder.encode(configuredId, "UTF-8").replace("+", "%20")
        val secret = config.subIdSecret?.trim()?.takeIf { it.isNotEmpty() }
        if (secret != null && !opaqueSessionBucket.isNullOrBlank()) {
            if (!isValidOpaqueSessionBucket(opaqueSessionBucket)) {
                return L1LinkResolution.Blocked("invalid_session_bucket")
            }
            val subId = anonymousSubId(opaqueSessionBucket, spec.partnerId, secret)
            finalParams += spec.subIdParam to subId
        }
        val rebuiltQuery = finalParams.joinToString("&") { (k, v) -> if (v.isEmpty()) k else "$k=$v" }
        val attributedUrl = if (rebuiltQuery.isEmpty()) baseWithoutQuery else "$baseWithoutQuery?$rebuiltQuery"
        return L1LinkResolution.OpenCustomTab(
            url = attributedUrl,
            host = host,
            partnerId = spec.partnerId,
            officialOnly = false,
            affiliateActive = true,
            disclosureRequired = true,
        )
    }

    private fun parseSafeHttpsUri(raw: String): URI? {
        if (raw.length > 2048 || raw.any { it.isISOControl() || it.isWhitespace() }) return null
        val uri = try {
            URI(raw)
        } catch (_: URISyntaxException) {
            return null
        }
        if (!uri.scheme.equals("https", ignoreCase = true)) return null
        if (uri.rawUserInfo != null || uri.userInfo != null) return null
        if (uri.port !in setOf(-1, 443)) return null
        val host = uri.host?.lowercase() ?: return null
        if (host.isEmpty() || host == "localhost" || host.endsWith(".local")) return null
        if (host.matches(Regex("^\\d+\\.\\d+\\.\\d+\\.\\d+$")) || ':' in host) return null
        return uri
    }
}
