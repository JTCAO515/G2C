package cn.go2china.android.hk.me

import cn.go2china.android.journey.response
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.time.Instant
import javax.crypto.KeyGenerator

class TravelerMeTest {
    @get:Rule val folder = TemporaryFolder()
    private fun phrase(text: String = "请帮我叫车。",key: String = id()) =
        PocketCard(key,CardKind.PHRASE,"私有标题","Private title",text,"A taxi, please.",emptySet(),false)

    @Test fun cityOrderStableAndComplete() {
        assertEquals(listOf("beijing","shanghai","chengdu","hangzhou","xian","chongqing","guangzhou","shenzhen"),
            stamps.take(8).map { it.id })
        assertEquals(41,stamps.map { it.id }.distinct().size)
        assertEquals(41,stamps.map { it.art }.distinct().size)
        assertEquals(listOf("beijing","shanghai","x","y"),orderStamps(listOf("lio","x","shanghai","y","beijing","x")) { it })
        assertEquals(avatars,portraits.keys)
    }

    @Test fun rapidTapsNeverExportAnotherCityOrSignedPreview() {
        val draft = InvitationDraft("zh")
        val beijing = draft.selected
        val shanghai = draft.select("shanghai")
        val chengdu = draft.select("chengdu")
        val hangzhou = draft.select("hangzhou")
        assertTrue(hangzhou.source.matches(Regex("SRC-[A-F0-9]{12}")))
        for (late in listOf(beijing,chengdu,shanghai)) {
            assertEquals(hangzhou.source,late.source)
            assertFalse(draft.canUse(late,true))
        }
        assertFalse(draft.canUse(hangzhou,false))
        assertTrue(draft.canUse(hangzhou,true))
        val signed = draft.select("hangzhou","Traveler")
        assertFalse(draft.canUse(hangzhou,true))
        assertFalse(signed.toString().contains("Traveler"))
        draft.select("hangzhou")
        assertFalse(draft.canUse(signed,true))
        assertFalse(draft.canUse(hangzhou.copy(language = "en"),true))
        assertNotEquals(hangzhou.source,InvitationDraft("zh").selected.source)
        for (bad in listOf("G2C@09","example@example.com","123456","A\nB","https://example.org",".".repeat(30)))
            assertThrows(IllegalArgumentException::class.java) { draft.select("beijing",bad) }
    }

    @Test fun cardsRequireTravelerConfirmationAndOmitPrivateLabels() {
        val selected = setOf(Food.NoPork,Food.Peanut,Food.NoAlcohol)
        fun food(set: Set<Food>,confirmed: Boolean) = PocketCard(id(),CardKind.FOOD,"Secret","Secret","","",set,confirmed)
        assertThrows(IllegalArgumentException::class.java) { food(selected,false) }
        assertThrows(IllegalArgumentException::class.java) { food(emptySet(),true) }
        val card = food(selected,true)
        assertTrue(card.face().note)
        assertTrue(card.face().zh.contains("花生"))
        assertTrue(card.face().zh.contains("请不要放酒。"))
        assertFalse(card.face().zh.contains("Secret"))
        assertFalse(phrase().face().en.contains("Private title"))
        assertFalse(phrase().toString().contains("请帮我"))
        val raw = Wallet.empty().save(card).encode().decodeToString()
        assertThrows(IllegalArgumentException::class.java) { Wallet.decode(raw.replace("true","false").toByteArray()) }
        assertThrows(IllegalArgumentException::class.java) { Wallet.decode(raw.replace("Peanut","Unknown").toByteArray()) }
        assertThrows(IllegalArgumentException::class.java) { phrase(" ") }
        assertThrows(IllegalArgumentException::class.java) { phrase("人".repeat(241)) }
        assertThrows(IllegalArgumentException::class.java) { Wallet(id(),List(21) { food(selected,true) }) }
        assertThrows(IllegalArgumentException::class.java) { Wallet(id(),List(101) { phrase() }) }
    }

    @Test fun encryptedOwnerIsolationStaleWriteAndReadback() {
        val owner = Fixture()
        val dir = folder.newFolder()
        val secret = KeyGenerator.getInstance("AES").generateKey()
        val store = WalletStore(owner,dir) { _,_ -> secret }
        val empty = store.read()
        val card = phrase()
        val first = store.commit(empty,empty.save(card))
        val file = dir.listFiles()!!.single()
        assertFalse(file.name.contains(owner.scope))
        assertFalse(file.readBytes().decodeToString().contains(card.zh))
        assertEquals(card.zh,WalletStore(Fixture(),dir) { _,_ -> secret }.read().cards.single().zh)
        val other = Fixture().apply { scope = "other" }
        val second = WalletStore(other,dir) { _,_ -> secret }
        assertTrue(second.read().cards.isEmpty())
        val otherEmpty = second.read()
        second.commit(otherEmpty,otherEmpty.save(phrase("第二个账号")))
        val otherFile = dir.listFiles()!!.first { it != file }
        file.copyTo(otherFile,overwrite = true)
        assertThrows(WalletFailure::class.java) { second.read() }
        assertThrows(WalletFailure::class.java) { store.commit(empty,empty.clearSaved()) }
        val changed = store.commit(first,first.save(phrase("更新",card.key)))
        assertEquals("更新",changed.cards.single().zh)
        val removed = store.commit(changed,changed.remove(changed.cards.single()))
        assertTrue(removed.cards.isEmpty())
        val again = store.commit(removed,removed.save(card))
        assertTrue(store.commit(again,again.clearSaved()).cards.isEmpty())
        file.writeBytes(byteArrayOf(1,2))
        assertThrows(WalletFailure::class.java) { store.read() }
        assertThrows(WalletFailure::class.java) { store.commit(empty,empty.save(card)) }
        assertArrayEquals(byteArrayOf(1,2),file.readBytes())
    }

    @Test fun switchingDuringEncryptionStopsCommit() {
        val owner = Fixture()
        val root = folder.newFolder()
        val store = WalletStore(owner,root) { _,_ ->
            owner.active = false
            KeyGenerator.getInstance("AES").generateKey()
        }
        val before = store.read()
        assertThrows(WalletFailure::class.java) { store.commit(before,before.save(phrase())) }
        assertTrue(root.listFiles()!!.isEmpty())
        assertTrue(owner.requests.isEmpty())
    }

    @Test fun replyFeedbackCarriesOnlyOriginalIdAndTypedText() {
        val client = Authenticated()
        val issue = Feedback(MeApi(client),"test","example",message = "verified-mid")
        assertTrue(client.requests.isEmpty())
        client.replyTo = { req ->
            val body = response(req.body!!).exact("problem","expectation","references","action_id")
            assertEquals("verified-mid",body.list("references").single().obj().exact("kind","id").str("id"))
            val source = mapOf("message_id" to "verified-mid","conversation_id" to "chat","generation" to "gen",
                "message_sequence" to 1,"run_id" to "r","message_input_sha256" to "f".repeat(64),
                "run_status_at_read" to "completed","event_highwater_at_read" to 0)
            answer("receipt" to mapOf("action_id" to body.str("action_id"),"status" to "submitted",
                "submitted_at" to TIME,"input_sha256" to req.body.sha(),"message_en" to "Feedback submitted.",
                "message_zh" to "反馈已提交。","source" to source))
        }
        assertEquals(Instant.parse(TIME),issue.submit())
        assertEquals(1,client.requests.size)
    }
}
