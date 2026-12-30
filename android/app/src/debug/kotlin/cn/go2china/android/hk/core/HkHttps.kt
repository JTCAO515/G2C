package cn.go2china.android.hk.core

import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URI
import java.net.URISyntaxException
import java.util.concurrent.ScheduledThreadPoolExecutor
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLSocket
import javax.net.ssl.SSLSocketFactory

/** Callback rechecks ownership immediately before dispatch, including for non-Bearer calls. */
internal fun interface HkTransport {
    fun send(request: HkRequest, bearer: () -> String?): HkResponse
}

private const val HOST = "api-beta.go2china.space"
private const val LIMIT = 16 * 1024 * 1024
private val REPEATABLE_SAFE_RESPONSE_HEADERS = setOf("vary", "via", "link", "cache-control", "warning")

internal fun activeHkApiHost(): String =
    cn.go2china.android.BuildConfig.G2C_API_HOST.trim().ifEmpty {
        if (cn.go2china.android.BuildConfig.DEBUG) HOST else "api.go2china.space"
    }

private fun accepted(ok: Boolean) {
    if (!ok) throw IOException("Unsupported HK exchange")
}

internal fun HkRequest.validate() {
    accepted(maxRequestBytes in 0..LIMIT && maxResponseBytes in 0..LIMIT)
    accepted((body?.size ?: 0) <= maxRequestBytes)
    accepted(when (method) {
        "GET" -> body == null && contentType == null
        "POST", "PUT" -> body != null && contentType in setOf(
            "application/octet-stream", "application/json", "application/json; charset=utf-8"
        )
        else -> false
    })
    accepted(path.length <= 16384 && path.all { it in '!'..'~' })
    val uri = try { URI(path) } catch (_: URISyntaxException) { throw IOException("Invalid HK path") }
    accepted(uri.scheme == null && uri.rawAuthority == null && uri.rawFragment == null)
    val route = path.substringBefore('?').replace("%3A", ":", ignoreCase = true)
    accepted(route.matches(Regex("/v[1-7]/[a-zA-Z0-9._~:/-]+")) && route.split('/').drop(1).none {
        it.isEmpty() || it == "." || it == ".."
    })
    accepted(headers.keys.map { it.lowercase() }.distinct().size == headers.size)
    for ((key, value) in headers) {
        accepted(value.length in 1..512 && value.all { it in ' '..'~' })
        accepted(when (key.lowercase()) {
            "accept" -> true
            "last-event-id" -> value.matches(Regex("(?:seq:)?[0-9]{1,19}"))
            "x-cj-trip-content" -> value == "provenance.1"
            else -> false
        })
    }

    // Capability destinations are disjoint from account and public traffic.
    val cleanup = method == "GET" && route.matches(Regex("/v1/account-cleanup-operations/[a-zA-Z0-9_.:-]+")) ||
        method == "POST" && route.matches(Regex("/v[1-4]/cleanup-device-receipts"))
    val device = method == "POST" && route.matches(Regex("/v[1-4]/cleanup-device-calls")) ||
        method == "GET" && route.matches(Regex("/v([1-4]/cleanup-device-calls/[a-zA-Z0-9_.:-]+|[34]/cleanup-device-call-actions|[12]/cleanup-device-completions/[a-zA-Z0-9_.:-]+)"))
    accepted(cleanup == (auth is HkAuth.Cleanup) && device == (auth is HkAuth.Device))
    if (route.startsWith("/v1/app-content/") || route.startsWith("/v1/tools/hotel/out/")) {
        accepted(auth == HkAuth.Public && method == "GET")
    }
    if (route.endsWith("/demo-invite-sessions")) {
        accepted(route == "/v2/demo-invite-sessions" && method == "POST" && auth == HkAuth.Public)
    }
}

internal fun isStreamingHkPath(path: String): Boolean {
    val basePath = path.substringBefore('?').replace("%3A", ":", ignoreCase = true)
    return basePath in setOf("/v1/run-events", "/v2/run-events") ||
        basePath.matches(Regex("/v2/turns/[a-zA-Z0-9_.:-]+/events"))
}

// Exactly one TLS connection and one HTTP/1.1 request. No shared cookies, cache, authenticator,
// automatic redirect or transparent replay of a metered request after a lost response.
internal object HkHttps : HkTransport {
    private val deadlines = ScheduledThreadPoolExecutor(1) { task ->
        Thread(task, "HK deadline").apply { isDaemon = true }
    }.apply { removeOnCancelPolicy = true }

    override fun send(request: HkRequest, bearer: () -> String?): HkResponse {
        request.validate()
        val targetHost = activeHkApiHost()
        try {
            Socket().use { socket ->
                socket.connect(InetSocketAddress(targetHost, 443), 15000)
                val factory = SSLSocketFactory.getDefault() as SSLSocketFactory
                (factory.createSocket(socket, targetHost, 443, true) as SSLSocket).use { tls ->
                    tls.soTimeout = 90000
                    tls.sslParameters = tls.sslParameters.apply { endpointIdentificationAlgorithm = "HTTPS" }
                    tls.startHandshake()
                    // SO_TIMEOUT covers reads only. Bound stalled uploads and slow trickles too.
                    val streaming = isStreamingHkPath(request.path)
                    val deadline = deadlines.schedule({ socket.close() }, if (streaming) 630L else 120L, TimeUnit.SECONDS)
                    try {
                        write(request, tls.outputStream, bearer(), targetHost)
                        return read(tls.inputStream.buffered(), request.maxResponseBytes)
                    } finally {
                        deadline.cancel(false)
                    }
                }
            }
        } catch (_: SecurityException) {
            throw IOException("Network permission denied")
        }
    }

    internal fun write(request: HkRequest, output: OutputStream, bearer: String?, host: String = HOST) = with(request) {
        val authorization = when (val mode = auth) {
            HkAuth.Session -> "Bearer" to (bearer ?: throw HkSessionLost())
            HkAuth.Public -> null
            is HkAuth.Cleanup -> "Cleanup" to mode.capability
            is HkAuth.Device -> "Device" to mode.capability
        }
        val head = buildString {
            append("$method $path HTTP/1.1\r\nHost: $host\r\n")
            append("Connection: close\r\nAccept-Encoding: identity\r\nCache-Control: no-store\r\n")
            headers.forEach { (name, value) -> append("$name: $value\r\n") }
            authorization?.let { (scheme, token) ->
                accepted(token.length in 1..16384 && token.all { it in '!'..'~' && it != ',' })
                append("Authorization: $scheme $token\r\n")
            }
            body?.let { append("Content-Type: $contentType\r\nContent-Length: ${it.size}\r\n") }
            append("\r\n")
        }
        output.write(head.toByteArray(Charsets.US_ASCII))
        body?.let { output.write(it) }
        output.flush()
    }

    // Require explicit framing. An early close must never turn partial bytes into a successful reply.
    internal fun read(input: InputStream, limit: Int): HkResponse {
        var metadata = 65536
        fun line(): String {
            val text = StringBuilder()
            while (true) {
                accepted(--metadata > 0)
                val c = input.read()
                if (c == 13) {
                    accepted(input.read() == 10)
                    return text.toString()
                }
                accepted(c in 32..126 || c == 9)
                text.append(c.toChar())
            }
        }
        val statusLine = line()
        accepted(statusLine.matches(Regex("HTTP/1\\.[01] [2-5][0-9]{2}( .*)?")))
        val status = statusLine.substring(9, 12).toInt()
        val headers = linkedMapOf<String, String>()
        while (true) {
            val header = line()
            if (header.isEmpty()) break
            val name = header.substringBefore(':').lowercase()
            accepted(':' in header && name.matches(Regex("[a-z0-9-]+")))
            if (name == "set-cookie") continue
            val value = header.substringAfter(':').trim()
            if (name in headers) {
                accepted(name in REPEATABLE_SAFE_RESPONSE_HEADERS)
                val combined = headers.getValue(name) + ", " + value
                accepted(combined.length <= 4096)
                headers[name] = combined
            } else {
                headers[name] = value
            }
        }
        accepted(headers["content-encoding"]?.lowercase() in setOf(null, "identity"))
        val size = headers["content-length"]
        val encoding = headers["transfer-encoding"]
        val bytes = ByteArrayOutputStream()
        val buffer = ByteArray(8192)
        fun take(count: Int) {
            accepted(count in 0..(limit - bytes.size()))
            var left = count
            while (left > 0) {
                val n = input.read(buffer, 0, minOf(left, buffer.size))
                accepted(n > 0)
                bytes.write(buffer, 0, n)
                left -= n
            }
        }
        when {
            status == 204 || status == 304 -> accepted(encoding == null && (size == null || size == "0"))
            encoding == null && size != null -> {
                accepted(size.matches(Regex("[0-9]+")))
                take(size.toIntOrNull() ?: throw IOException("Invalid length"))
            }
            encoding.equals("chunked", true) && size == null -> {
                while (true) {
                    val length = line()
                    accepted(length.matches(Regex("[0-9A-Fa-f]{1,8}")))
                    val n = length.toIntOrNull(16) ?: throw IOException("Invalid chunk")
                    take(n)
                    accepted(line().isEmpty())
                    if (n == 0) break
                }
            }
            else -> throw IOException("Missing or ambiguous framing")
        }
        return HkResponse(status, bytes.toByteArray(), headers)
    }
}
