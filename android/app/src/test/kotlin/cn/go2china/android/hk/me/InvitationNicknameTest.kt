package cn.go2china.android.hk.me

import org.junit.Assert.*
import org.junit.Test

class InvitationNicknameTest {
    private val client = Authenticated()
    private val api = MeApi(client)
    private fun read(name: String?): Profile {
        client.replyTo = { req ->
            assertEquals("GET",req.method)
            assertEquals("/v4/me/profile",req.path)
            reply(bytes("version" to "ME-PROFILE.1","preferred_name" to name,"birth_year_month" to "1991-04",
                "help_with" to listOf("food"),"needs" to emptyList<String>(),"needs_other" to null,
                "updated_at" to TIME,"min_age" to 18).decodeToString())
        }
        return api.profile()
    }

    @Test fun onlyExplicitChoiceAddsNicknameWithoutAnotherRead() {
        val name = requireNotNull(InvitationNickname.fromRequestedProfile(api,read("River")))
        val draft = InvitationDraft("en",api)
        assertNull(draft.selected.signature)
        assertNull(draft.move("shanghai").signature)
        val unsigned = draft.selected
        val signed = draft.signAs(name)
        assertEquals("River",signed.signature)
        assertFalse(draft.canUse(unsigned,true))
        assertFalse(name.toString().contains("River"))
        assertFalse(signed.toString().contains("River"))
        assertTrue(draft.canUse(signed,true))
        val other = draft.move("chengdu")
        assertFalse(draft.canUse(signed,true))
        assertEquals("River",other.signature)
        draft.select(other.city)
        assertFalse(draft.usingNickname())
        assertNull(draft.selected.signature)
        assertFalse(draft.canUse(other,true))
        assertFalse(draft.canUse(other.copy(city = "chengdu"),true))
        val reselected = draft.signAs(name)
        assertNotEquals(other,reselected)
        assertFalse(draft.canUse(other,true))
        assertNull(InvitationDraft("en",api).selected.signature)
        assertEquals(1,client.requests.size)
    }

    @Test fun renameAndReadFailureInvalidateSignedPreview() {
        val old = requireNotNull(InvitationNickname.fromRequestedProfile(api,read("River")))
        val draft = InvitationDraft("zh",api)
        val signed = draft.signAs(old)
        val changed = read("小林")
        assertFalse(old.matches(changed,api))
        old.revoke()
        assertNull(old.current(api))
        assertFalse(draft.canUse(signed,true))
        issue(Issue.SESSION) { draft.signAs(old) }
        assertNull(draft.move("beijing").signature)
        val updated = requireNotNull(InvitationNickname.fromRequestedProfile(api,changed))
        assertTrue(updated.matches(changed,api))
        assertEquals("小林",draft.signAs(updated).signature)
        updated.revoke()
        assertFalse(draft.canUse(draft.selected,true))
        val manual = draft.select("beijing","Pine")
        assertTrue(draft.canUse(manual,true))
        assertFalse(draft.usingNickname())
    }

    @Test fun accountChangeAndSameAccountReloginRejectOldChoice() {
        val name = requireNotNull(InvitationNickname.fromRequestedProfile(api,read("River")))
        val draft = InvitationDraft("zh",api)
        val signed = draft.signAs(name)
        val other = MeApi(Authenticated())
        assertNull(name.current(other))
        issue(Issue.SESSION) { InvitationDraft("en",other).signAs(name) }
        issue(Issue.SESSION) { InvitationDraft("en",MeApi(client)).signAs(name) }
        client.active = false
        assertNull(name.current(api))
        assertFalse(draft.canUse(signed,true))
        issue(Issue.SESSION) { draft.signAs(name) }
    }

    @Test fun onlyPlainProfileNamesAndSeparateManualLimit() {
        for (name in listOf(null,"demo@example.org","G2C@09","CJ_Tester@32","12345","https://example.org",
            "@handle","A.B","---","李 123","＋１２３４５","D1-abcdefghijkl.abcdefghijklmn"))
            assertNull(InvitationNickname.fromRequestedProfile(api,read(name)))
        val nickname = requireNotNull(InvitationNickname.fromRequestedProfile(api,read("É".repeat(30))))
        val draft = InvitationDraft("en",api)
        assertEquals(30,draft.signAs(nickname).signature!!.length)
        assertThrows(IllegalArgumentException::class.java) { draft.select("xian","a".repeat(25)) }
        val alias = draft.select("xian","Jean-Luc")
        assertEquals("Jean-Luc",alias.signature)
        assertFalse(draft.usingNickname())
    }
}
