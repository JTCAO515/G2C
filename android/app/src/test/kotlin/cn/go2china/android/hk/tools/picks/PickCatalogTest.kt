package cn.go2china.android.hk.tools.picks

import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.io.DataInputStream

class PickCatalogTest {
    private val assets = File("src/main/assets")
    private val artwork = File(assets, "tf105h/PlaceThumbs")
    private val files = artwork.list()!!.toSet()
    private val bytes = File(assets, PICKS_FILE).readBytes()
    private val picks = readPicks(bytes, files)

    @Test fun bundledCategoriesAndIllustrationsAreComplete() {
        assertEquals(335, picks.size)
        assertEquals(14, picks.map { it.city }.distinct().size)
        assertEquals(mapOf(Category.Hotels to 39, Category.Food to 45, Category.Sights to 251),
            picks.groupingBy { it.category }.eachCount())
        assertEquals(474, files.size)
        val resolvedThumbs = picks.mapNotNull { it.thumbnail }.toSet()
        assertEquals(335, resolvedThumbs.size)
        assertTrue(files.containsAll(resolvedThumbs))
        val dimensions = mutableMapOf<Pair<Int, Int>, Int>()
        for (file in files) {
            DataInputStream(File(artwork, file).inputStream().buffered()).use { jpg ->
                assertEquals(file, 0xffd8, jpg.readUnsignedShort())
                // Skip metadata until the baseline (0xFFC0) or progressive (0xFFC2) JPEG frame header.
                var marker = jpg.readUnsignedShort()
                while (marker != 0xffc0 && marker != 0xffc2) {
                    val length = jpg.readUnsignedShort() - 2
                    assertTrue(file, length >= 0)
                    assertEquals(file, length, jpg.skipBytes(length))
                    marker = jpg.readUnsignedShort()
                }
                jpg.skipBytes(3)
                val height = jpg.readUnsignedShort()
                val width = jpg.readUnsignedShort()
                val dim = width to height
                assertTrue(file, dim == (384 to 384) || dim == (512 to 512))
                dimensions[dim] = (dimensions[dim] ?: 0) + 1
            }
        }
        assertEquals(mapOf((384 to 384) to 199, (512 to 512) to 275), dimensions)
    }

    @Test fun beijingPreviewUsesRealNamesAndAnExactArtworkMatch() {
        val beijing = Selection(Category.Sights, "beijing").results(picks, false)
        assertEquals("北京奥林匹克公园", beijing.first().name.zh)
        assertEquals("pl_bj_aolinpike_thumb.jpg", beijing.first().thumbnail)
        val wall = beijing[2]
        assertEquals("pl_bj_badaling_thumb.jpg", wall.thumbnail)
        assertTrue(wall.question(true).contains("八达岭长城"))
        assertTrue(wall.question(false).contains("Badaling Great Wall"))
        assertTrue(beijing.dropWhile { !it.backup }.all { it.backup })
        assertTrue(readPicks(bytes, emptySet()).all { it.thumbnail == null })
        for (other in listOf("../pl_bj_badaling_thumb.png", "pl_bj_cstm_thumb.png", "https://example.invalid/x.png")) {
            val altered = bytes.decodeToString().replace("pl_bj_badaling_thumb.png", other)
            assertNull(readPicks(altered.toByteArray(), files).single { it.id == wall.id }.thumbnail)
        }
    }

    @Test fun hotelsFilterAgainstBothNamesWithoutInventingRecommendations() {
        val hotels = Selection(Category.Hotels, "beijing", band = "<500")
        val aloft = hotels.copy(keyword = "  aLOFt ").results(picks, true).single()
        assertEquals("北京海淀雅乐轩酒店", aloft.name.zh)
        assertSame(aloft, hotels.copy(keyword = "雅乐轩").results(picks, false).single())
        assertTrue(hotels.copy(recommendedOnly = true).results(picks, true).isEmpty())
        assertTrue(hotels.copy(keyword = "雅乐轩", band = ">2000").results(picks, true).isEmpty())
        assertTrue(hotels.changeCity("qingdao").results(picks, true).isEmpty())
        val all = Selection(Category.Hotels).results(picks, false)
        assertEquals("Higher guide tier", all.first { it.band == ">2000" }.comparison(aloft, false))
        assertEquals(39, all.size)
    }

    @Test fun cityClearsTypeAndNameSortUsesTheDisplayLanguage() {
        val restaurants = Selection(Category.Food, "beijing", kind = "halal")
        val matches = restaurants.results(picks, false)
        assertTrue(matches.isNotEmpty() && matches.all { it.city == "beijing" && it.kind == "halal" })
        assertTrue(matches.first().question(true).contains("点餐"))
        assertTrue(matches.first().question(false).contains("order in Chinese"))
        assertNull(restaurants.changeCity("shanghai").kind)
        assertEquals(1, restaurants.changeCity("shanghai").results(picks, false).size)
        val museums = Selection(Category.Sights, kind = "museum", byName = true)
        val en = museums.results(picks, false)
        val zh = museums.results(picks, true)
        assertEquals(71, en.size)
        assertEquals(en.toSet(), zh.toSet())
        assertNotEquals(en, zh)
        assertEquals(picks.filter { it.city == "beijing" }, Selection(Category.ForYou, "beijing").results(picks, false))
    }

    @Test fun invalidRowsFailClosedAndIneligibleHotelsAreRemoved() {
        val original = bytes.decodeToString()
        for ((from, to) in listOf(
            "g2c-places-app.1" to "g2c-places-app.2",
            "pl_bj_badachu" to "pl_bj_badaling",
            "pl_bj_badachu" to "../unsafe",
            "\"accepts_foreigners\":true" to "\"accepts_foreigners\":\"true\"",
            "\"name_zh\":" to "\"name_zh\":\"duplicate\",\"name_zh\":",
        )) {
            assertThrows(IllegalArgumentException::class.java) {
                readPicks(original.replaceFirst(from, to).toByteArray(), files)
            }
        }
        val denied = original.replace("\"accepts_foreigners\":true", "\"accepts_foreigners\":false")
        assertTrue(readPicks(denied.toByteArray(), files).none { it.category == Category.Hotels })
    }
}
