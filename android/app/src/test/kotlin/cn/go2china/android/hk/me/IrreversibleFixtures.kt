package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.HkRequest

// No deletion dispatch code in the APK. Even this test adapter requires the actual local fixture.
internal fun Erasure.submit(confirmedDerivedRange: Boolean): ErasureProgress {
    require(api.client is Fixture && confirmedDerivedRange && expected < Long.MAX_VALUE)
    val body = bytes("version" to "MEMORY-ERASURE@1","action_id" to action,"item_id" to item,
        "expected_version" to expected,"derived_range" to range)
    return api.send(HkRequest("POST","/v1/memory-erasures",body),action,stop = item) { decode(it,true) }
}

internal fun Prepared.confirm(confirmation: String): AccountStatus {
    require(api.client is Fixture && phase == "prepared" && confirmation == "DELETE_ACCOUNT")
    val body = bytes("confirmation" to confirmation,"registry_digest" to registry,"version" to "CLEANUP-API@1")
    return api.send(HkRequest("POST","/v1/account-cleanup-operations/$operation/confirmation",body),
        "confirm-$operation",retire = true,decode = ::decode)
}
