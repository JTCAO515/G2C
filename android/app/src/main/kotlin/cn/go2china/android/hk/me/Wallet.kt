package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.journey.response
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.GeneralSecurityException
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

// Closed lists and staff-facing copy from the 105 LioFoodAllergen / LioMyCardFoodAvoidance.
internal enum class Food(val zh: String,val en: String,val request: String? = null,val gloss: String? = null) {
    Peanut("花生","Peanuts"), Nuts("坚果（核桃、杏仁、腰果等）","Tree nuts (walnuts, almonds, cashews…)"),
    Shellfish("虾蟹贝类","Shellfish"), Fish("鱼","Fish"), Egg("鸡蛋","Eggs"),
    Milk("牛奶和奶制品","Milk and dairy"), Wheat("小麦（面粉、面条、酱油）","Wheat (flour, noodles, soy sauce)"),
    Soy("大豆和豆制品","Soy"), Sesame("芝麻","Sesame"),
    Halal("清真","Halal","我只吃清真食品，请不要放猪肉和酒，也请不要用猪油。","I only eat halal food: no pork, lard or alcohol, please."),
    Vegetarian("素食","Vegetarian","我吃素，请不要放肉、鱼和海鲜，也不要用肉汤和猪油。","I'm vegetarian: no meat, fish, seafood, meat broth or lard, please."),
    NoPork("不吃猪肉","No pork","我不吃猪肉。","I don't eat pork."),
    NoBeef("不吃牛肉","No beef","我不吃牛肉。","I don't eat beef."),
    NoAlcohol("不含酒","No alcohol","请不要放酒。","No alcohol in the food, please."),
    NoSpicy("不吃辣","No spicy food","请不要放辣椒。","No chilli, please."),
    NoCoriander("不吃香菜","No coriander","请不要放香菜。","No coriander, please.")
}
internal enum class CardKind { PHRASE, FOOD }
internal class Face(val zh: String,val en: String,val note: Boolean = false)
internal const val WARNING_ZH = "请本人直接与店员确认配料和做法，本卡不保证食品安全。"
internal const val WARNING_EN = "Please confirm ingredients and preparation directly with staff. This card cannot guarantee food safety."

internal class PocketCard(
    val key: String, val kind: CardKind, val titleZh: String, val titleEn: String, val zh: String, val en: String,
    choices: Set<Food>, val confirmed: Boolean,
) {
    val foods = Food.entries.filter { it in choices }
    init {
        require(UUID.fromString(key).toString() == key)
        for ((text,limit) in listOf(titleZh to 60,titleEn to 60,zh to 240,en to 320)) {
            require(text.codePointCount(0,text.length) <= limit && text == text.trim() &&
                text.none { it.isISOControl() && it != '\n' && it != '\t' } &&
                text.toByteArray().decodeToString() == text)
        }
        when (kind) {
            CardKind.FOOD -> require(confirmed && foods.isNotEmpty() && zh.isEmpty() && en.isEmpty())
            CardKind.PHRASE -> require(zh.isNotEmpty() && foods.isEmpty() && !confirmed)
        }
    }

    fun title(chinese: Boolean): String {
        val custom = if (chinese) titleZh.ifEmpty { titleEn } else titleEn.ifEmpty { titleZh }
        if (custom.isNotEmpty()) return custom
        if (kind == CardKind.FOOD) return foods.joinToString(if (chinese) "、" else ", ") { if (chinese) it.zh else it.en }
        return if (chinese) zh else en.ifEmpty { zh }
    }

    // Explicitly project the display. A phrase label, account, date or record key is never staff copy.
    fun face(): Face {
        if (kind == CardKind.PHRASE) return Face(zh,en)
        val allergens = foods.filter { it.request == null }
        val limits = foods.filter { it.request != null }
        val main = mutableListOf<String>()
        val english = mutableListOf<String>()
        if (allergens.isNotEmpty()) {
            val names = allergens.joinToString("、") { it.zh }
            val labels = allergens.joinToString(", ") { it.en }
            main.add("我们这桌有人对${names}过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。")
            english.add("Someone at our table is allergic to $labels. Please leave it out, including in seasonings, sauces and stock, and please don't cook our food in a shared wok or shared oil. If you're not sure, please tell us.")
        }
        return Face((main + limits.mapNotNull { it.request }).joinToString("\n"),
            (english + limits.mapNotNull { it.gloss }).joinToString(" "),true)
    }

    fun encode() = mapOf("key" to key,"kind" to kind.name,"titleZh" to titleZh,"titleEn" to titleEn,
        "zh" to zh,"en" to en,"foods" to foods.map { it.name },"confirmed" to confirmed)
}

internal class Wallet(val revision: String,val cards: List<PocketCard>) {
    init {
        require(UUID.fromString(revision).toString() == revision && cards.map { it.key }.distinct().size == cards.size)
        require(cards.count { it.kind == CardKind.FOOD } <= 20 &&
            cards.count { it.kind == CardKind.PHRASE } <= 100)
    }
    fun save(card: PocketCard) = Wallet(id(),listOf(card) + cards.filterNot { it.key == card.key })
    fun remove(card: PocketCard) = Wallet(id(),cards.filterNot { it.key == card.key })
    fun clearSaved() = Wallet(id(),emptyList())
    fun encode() = bytes("version" to 1,"revision" to revision,"cards" to cards.map { it.encode() })

    companion object {
        fun empty() = Wallet(UUID(0,0).toString(),emptyList())
        fun decode(raw: ByteArray): Wallet {
            val root = response(raw).exact("version","revision","cards")
            require(root.number("version") == 1L)
            return Wallet(root.str("revision"),root.list("cards").map { entry ->
                val c = entry.obj().exact("key","kind","titleZh","titleEn","zh","en","foods","confirmed")
                fun string(key: String) = c.field(key).run { require(isJsonPrimitive && asJsonPrimitive.isString); asString }
                val foods = c.list("foods").map { Food.valueOf(it.string()) }
                require(foods.size == foods.distinct().size)
                PocketCard(c.str("key"),CardKind.valueOf(c.str("kind")),string("titleZh"),string("titleEn"),
                    string("zh"),string("en"),foods.toSet(),c.flag("confirmed"))
            })
        }
    }
}

internal class WalletFailure : IOException("Local cards unavailable")

// The key provider lives in the Android host. Ciphertext cannot be transplanted between accounts.
internal class WalletStore(
    private val client: HkClient, root: File, private val key: (String,Boolean) -> SecretKey,
) {
    private val owner = client.scope
    private val slot = "cards-" + owner.toByteArray().sha()
    private val path = File(root,slot)
    private fun checkSession() {
        if (owner.isBlank() || owner != client.scope || !client.isCurrent()) throw WalletFailure()
    }
    private fun <T> access(block: () -> T): T = synchronized(WalletStore::class.java) {
        checkSession()
        try {
            block().also { checkSession() }
        } catch (_: GeneralSecurityException) {
            throw WalletFailure()
        } catch (_: IllegalArgumentException) {
            throw WalletFailure()
        }
    }
    fun read(): Wallet = access {
        if (Files.notExists(path.toPath())) Wallet.empty() else {
            if (path.length() !in 29..1_000_000) throw WalletFailure()
            val raw = path.readBytes()
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE,key(slot,false),GCMParameterSpec(128,raw,0,12))
            cipher.updateAAD(slot.toByteArray())
            Wallet.decode(cipher.doFinal(raw,12,raw.size-12))
        }
    }
    fun commit(base: Wallet,next: Wallet): Wallet = access {
        if (read().revision != base.revision) throw WalletFailure()
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE,key(slot,true))
        cipher.updateAAD(slot.toByteArray())
        val encoded = cipher.iv + cipher.doFinal(next.encode())
        if (cipher.iv.size != 12 || encoded.size > 1_000_000) throw WalletFailure()
        val tmp = File.createTempFile("card-",".tmp",path.parentFile)
        try {
            FileOutputStream(tmp).use { out -> out.write(encoded); out.fd.sync() }
            checkSession()
            Files.move(tmp.toPath(),path.toPath(),StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING)
        } finally {
            Files.deleteIfExists(tmp.toPath())
        }
        read().also { if (it.revision != next.revision) throw WalletFailure() }
    }
}
