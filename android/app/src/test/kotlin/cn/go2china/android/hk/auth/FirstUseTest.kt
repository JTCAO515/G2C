package cn.go2china.android.hk.auth

import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.me.*
import cn.go2china.android.journey.response
import java.io.IOException
import org.junit.Assert.*
import org.junit.Test

class FirstUseTest {
    private val calls = mutableListOf<HkRequest>()
    private var active = true
    private var name = "River"
    private var lose = false
    private val client = object : HkClient {
        override val scope = "local"
        override fun isCurrent() = active
        override fun execute(request: HkRequest): HkResponse {
            assertEquals("/v4/me/profile", request.path)
            calls.add(request)
            if (request.method == "PUT" && lose) throw IOException()
            val data = """{"version":"ME-PROFILE.1","preferred_name":"$name","birth_year_month":null,"help_with":["food"],"needs":[],"needs_other":null,"updated_at":null,"min_age":18}"""
            return HkResponse(200, data.toByteArray(), mapOf(
                "Content-Type" to "application/json", "X-Request-ID" to "00000000-0000-4000-8000-000000000001"))
        }
    }
    private val api = MeApi(client)
    private val setup = FirstUse(api)

    @Test fun verifiedNameNeverSendsOtherProfileFields() {
        assertTrue(calls.isEmpty())
        assertFalse(setup.read())
        assertEquals("River", setup.profile?.name)
        name = "Lake"
        setup.save(ProfileEdit.Name(api, name))
        assertNotNull(setup.pending)
        assertEquals(setOf("preferred_name", "version"), response(calls.last().body!!).keySet())
        assertTrue(setup.read())
        assertNull(setup.pending)
        assertEquals(listOf("GET","PUT","GET"), calls.map { it.method })
    }

    @Test fun lostWriteCanOnlyBeCheckedBeforeAnotherEdit() {
        setup.read()
        lose = true
        val edit = ProfileEdit.Help(api, setOf("translate"))
        assertEquals(Issue.UNKNOWN, assertThrows(MeFailure::class.java) { setup.save(edit) }.issue)
        assertEquals(Issue.PENDING, assertThrows(MeFailure::class.java) { setup.save(edit) }.issue)
        assertEquals(setOf("help_with","version"), response(calls.last().body!!).keySet())
        assertFalse(setup.read())
        assertEquals(setOf("food"), setup.profile?.help)
        assertEquals(1, calls.count { it.method == "PUT" })
    }

    @Test fun noCrossOwnerAndNoSensitiveWrites() {
        setup.read()
        assertThrows(IllegalArgumentException::class.java) { setup.save(ProfileEdit.Birth(api, "2000-01")) }
        assertThrows(IllegalArgumentException::class.java) { setup.save(ProfileEdit.Name(api, null)) }
        assertThrows(IllegalArgumentException::class.java) { setup.save(ProfileEdit.Needs(api, setOf("allergy"), null, null)) }
        assertThrows(MeFailure::class.java) { setup.save(ProfileEdit.Name(MeApi(client), "Lake")) }
        active = false
        assertThrows(MeFailure::class.java) { setup.read() }
        assertEquals(1, calls.size)
    }

    @Test fun newPasswordsUseNormalizedCodePointCountAndEmail() {
        assertTrue(SetupRules("🌅".repeat(8), "abc").ready)
        assertFalse(SetupRules("🌅".repeat(7), "abc").ready)
        assertFalse(SetupRules("PＡSSWORD", "abc").ready)
        assertFalse(SetupRules("River@EXAMPLE.invalid", "river@example.invalid").ready)
        assertFalse(SetupRules("x".repeat(129), "abc").ready)
        assertFalse(SetupRules("a\nbcdefgh", "abc").ready)
    }

    @Test fun pastedCodeNeverUsesBrandDigitOrAnAmbiguousNumber() {
        assertEquals("123456", codeDigits("Go2China code 123 456"))
        assertEquals("012", codeDigits("01 2"))
        assertEquals("012345", codeDigits("01-23-45"))
        assertNull(codeDigits("123456 or 123450"))
        assertNull(codeDigits("2026-12-08"))
        assertNull(codeDigits("1234567"))
        assertNull(codeDigits("Go2China"))
    }
}
