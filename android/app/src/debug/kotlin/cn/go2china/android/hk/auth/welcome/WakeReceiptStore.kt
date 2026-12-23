package cn.go2china.android.hk.auth

import android.content.Context
import android.content.SharedPreferences

/**
 * Device-local UI completion marker for the first-time wake ceremony (parity with iOS LioWakeReceipt).
 * Strictly NOT a sign-in credential and never grants session access.
 */
internal interface WakeReceiptStorage {
    fun getBoolean(key: String): Boolean
    fun putBoolean(key: String, value: Boolean)
    fun remove(key: String)
    fun contains(key: String): Boolean
}

internal class InMemoryWakeReceiptStorage : WakeReceiptStorage {
    private val values = mutableMapOf<String, Boolean>()

    @Synchronized override fun getBoolean(key: String): Boolean = values[key] == true
    @Synchronized override fun putBoolean(key: String, value: Boolean) { values[key] = value }
    @Synchronized override fun remove(key: String) { values.remove(key) }
    @Synchronized override fun contains(key: String): Boolean = key in values
}

internal class SharedPrefsWakeReceiptStorage(private val prefs: SharedPreferences) : WakeReceiptStorage {
    override fun getBoolean(key: String): Boolean = prefs.getBoolean(key, false)
    override fun putBoolean(key: String, value: Boolean) {
        prefs.edit().putBoolean(key, value).commit()
    }
    override fun remove(key: String) {
        prefs.edit().remove(key).commit()
    }
    override fun contains(key: String): Boolean = prefs.contains(key)
}

internal data class WakeScope(val environment: String, val accountScope: String) {
    init {
        require(environment.isNotBlank() && accountScope.isNotBlank())
    }

    // Hash the combined identifier so no raw account ID or subject enters preference keys.
    internal val storageKey: String = "lio.redesign.wake.v1.${authSha256("$environment/$accountScope")}"
}

internal class WakeReceiptStore(private val storage: WakeReceiptStorage) {
    fun shouldPresent(scope: WakeScope, enabled: Boolean = true, isCurrent: () -> Boolean): Boolean {
        if (!enabled || !isCurrent()) return false
        return !storage.getBoolean(scope.storageKey)
    }

    fun complete(scope: WakeScope, isCurrent: () -> Boolean): Boolean {
        if (!isCurrent()) return false
        storage.putBoolean(scope.storageKey, true)
        return true
    }

    /** Inspection helper only. Never treat a true receipt as authentication proof. */
    fun isCompleted(scope: WakeScope): Boolean = storage.getBoolean(scope.storageKey)

    fun erase(scope: WakeScope) {
        storage.remove(scope.storageKey)
    }

    fun requireAbsent(scope: WakeScope) {
        check(!storage.contains(scope.storageKey)) { "Wake receipt still present" }
    }

    companion object {
        private const val PREFS_NAME = "lio-wake-receipts-v1"

        fun forApp(context: Context): WakeReceiptStore =
            WakeReceiptStore(SharedPrefsWakeReceiptStorage(context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)))
    }
}
