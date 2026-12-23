package cn.go2china.android.hk.core

import java.io.IOException

/** One session incarnation. Never carry a result into another client, even for the same scope. */
internal interface HkClient {
    val scope: String
    fun isCurrent(): Boolean

    /** Blocking, once only. HTTP failures retain their status. I/O failure is unknown for writes. */
    @Throws(IOException::class)
    fun execute(request: HkRequest): HkResponse
}

internal class HkSessionLost : IOException("Session unavailable")

/** Neither requests, credentials nor replies print their contents. path includes the encoded query. */
internal class HkRequest(
    val method: String,
    val path: String,
    val body: ByteArray? = null,
    val contentType: String? = if (body == null) null else "application/octet-stream",
    headers: Map<String, String> = emptyMap(),
    val maxRequestBytes: Int = 1_048_576,
    val maxResponseBytes: Int = 4_194_304,
    val auth: HkAuth = HkAuth.Session,
) {
    val headers = headers.toMap()
}

internal sealed interface HkAuth {
    data object Session : HkAuth
    data object Public : HkAuth
    class Cleanup(val capability: String) : HkAuth
    class Device(val capability: String) : HkAuth
}

internal class HkResponse(
    val status: Int,
    val body: ByteArray,
    val headers: Map<String, String> = emptyMap(),
) {
    fun header(name: String): String? =
        headers.entries.singleOrNull { it.key.equals(name, ignoreCase = true) }?.value
}
