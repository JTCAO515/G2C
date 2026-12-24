package cn.go2china.android

import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.ViewModelStore
import androidx.lifecycle.ViewModelStoreOwner
import cn.go2china.android.hk.auth.FirstUsePractice
import cn.go2china.android.hk.me.*
import org.junit.Assert.*
import org.junit.Test

class PracticeSessionTest {
    private fun recreated(store: ViewModelStore): PracticeSession {
        val owner = object : ViewModelStoreOwner { override val viewModelStore = store }
        return ViewModelProvider(owner)[PracticeSession::class.java]
    }

    @Test fun newActivityWithSameStoreKeepsConfirmedValuesOnlyUntilExit() {
        val store = ViewModelStore()
        val holder = recreated(store)
        val first = holder.enter()
        val flow = FirstUsePractice(MeApi(first), first.practice!!)
        flow.read()
        flow.required("River", "1992-04")
        val saved = flow.optional(setOf("food"), setOf("other"), "Quiet room")
        val resized = recreated(store).enter()
        assertSame(first, resized)
        val details = MeApi(resized).profile()
        assertEquals("River", details.name)
        assertEquals("1992-04", details.birth)
        assertEquals(setOf("food"), details.help)
        assertEquals("Quiet room", details.other)
        assertEquals(saved.consents, details.consents)
        holder.leave(resized)
        assertFalse(first.isCurrent())
        assertEquals(Issue.SESSION, assertThrows(MeFailure::class.java) { flow.read() }.issue)
        val again = holder.enter()
        assertNotSame(first, again)
        holder.leave(first) // A late disposal cannot sign out a newer L session.
        assertNull(MeApi(again).profile().updated)
        again.practice!!.birth(MeApi(again).profile(), "2008-11", "Sky")
        store.clear()
        assertFalse(again.isCurrent())
        val restarted = recreated(ViewModelStore()).enter()
        assertNull(MeApi(restarted).profile().name)
    }

    @Test fun expiredClientCannotResumeItsProfileDuringRecreation() {
        val holder = PracticeSession()
        val expired = holder.enter()
        val sample = expired.practice!!
        val saved = sample.birth(MeApi(expired).profile(), "2008-11", "Sky")
        expired.close()
        val fresh = holder.enter()
        assertNotSame(fresh, expired)
        assertEquals(Issue.SESSION, assertThrows(MeFailure::class.java) { sample.birth(saved, null) }.issue)
        assertNull(MeApi(fresh).profile().updated)
    }
}
