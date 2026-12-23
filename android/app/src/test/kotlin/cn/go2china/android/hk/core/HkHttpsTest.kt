package cn.go2china.android.hk.core

import java.io.ByteArrayOutputStream
import java.io.IOException
import org.junit.Assert.*
import org.junit.Test

class HkHttpsTest {
    private fun wire(request: HkRequest): ByteArray {
        request.validate()
        val output = ByteArrayOutputStream()
        HkHttps.write(request, output, "placeholder")
        return output.toByteArray()
    }

    @Test fun octetsQueryAndMetadataSurvive() {
        val payload = byteArrayOf(0, -1, 10, 13, 32)
        val request = HkRequest("PUT", "/v1/message-drafts", payload, maxRequestBytes = payload.size)
        val output = wire(request)
        assertArrayEquals(payload, output.takeLast(payload.size).toByteArray())
        val head = output.decodeToString().substringBefore("\r\n\r\n")
        assertTrue(head.startsWith("PUT /v1/message-drafts HTTP/1.1\r\nHost: api-beta.go2china.space\r\n"))
        assertTrue(head.contains("Content-Length: 5"))
        assertTrue(head.contains("Content-Type: application/octet-stream"))
        assertTrue(head.contains("Authorization: Bearer placeholder"))
        wire(HkRequest("GET", "/v7/trip-structured?trip_id=a%3Ab"))
        wire(HkRequest("GET", "/v1/travel-context-actions/app%3A1"))
        val query = "/v2/run-events?key=a%3Ab&n=2"
        assertTrue(wire(HkRequest("GET", query, headers = mapOf("Last-Event-ID" to "2")))
            .decodeToString().startsWith("GET $query HTTP/1.1"))
    }

    @Test fun rejectsRedirectTargetsTraversalInjectionAndImpersonation() {
        for (path in listOf("https://example.invalid/v1/a", "//other/v1/a", "/v1/a#frag", "/v1/a\r\nB: c",
            "/v1/../internal", "/v1/%2e%2e/a", "/internal/v1/feedback", "/v2/demo-invite-sessions", "/v1/a\\b")) {
            assertThrows(IOException::class.java) { wire(HkRequest("GET", path)) }
        }
        assertThrows(IOException::class.java) {
            wire(HkRequest("POST", "/v1/demo-invite-sessions", byteArrayOf(), auth = HkAuth.Public))
        }
        for (key in listOf("Host", "Authorization", "aUthORization", "X-G2C-Content", "Cookie", "Transfer-Encoding")) {
            assertThrows(IOException::class.java) { wire(HkRequest("GET", "/v1/a", headers = mapOf(key to "x"))) }
        }
        assertThrows(IOException::class.java) {
            wire(HkRequest("GET", "/v1/a", headers = mapOf("Accept" to "a\r\nHost: x")))
        }
        assertThrows(IOException::class.java) { wire(HkRequest("GET", "/v1/a", byteArrayOf(1))) }
        assertThrows(IOException::class.java) { wire(HkRequest("POST", "/v1/a", ByteArray(2), maxRequestBytes = 1)) }
        assertThrows(IOException::class.java) { wire(HkRequest("GET", "/v1/a", maxResponseBytes = Int.MAX_VALUE)) }
        wire(HkRequest("POST", "/v1/tools/menu/explain", ByteArray(1048577), "application/json",
            maxRequestBytes = 6 * 1024 * 1024))
    }

    @Test fun noAccountCredentialOnPublicOrCapabilityCalls() {
        val get = "/v1/account-cleanup-operations/op-1"
        val device = "/v4/cleanup-device-calls/id"
        val public = "/v1/app-content/beijing.json"
        for (path in listOf(get, device, public)) {
            assertThrows(IOException::class.java) { wire(HkRequest("GET", path)) }
        }
        val cleanup = HkAuth.Cleanup("test")
        val auth = HkAuth.Device("test")
        assertThrows(IOException::class.java) { wire(HkRequest("GET", device, auth = cleanup)) }
        assertThrows(IOException::class.java) { wire(HkRequest("GET", "/v1/journey", auth = auth)) }
        assertThrows(IOException::class.java) { wire(HkRequest("GET", device, auth = HkAuth.Device("x\r\ny"))) }
        assertFalse(wire(HkRequest("GET", public, auth = HkAuth.Public)).decodeToString().contains("Authorization"))
        for ((route, credential) in listOf(get to cleanup, device to auth)) {
            val head = wire(HkRequest("GET", route, auth = credential)).decodeToString()
            assertFalse(head.contains("Bearer"))
            assertTrue(head.contains("Authorization: " + if (route == get) "Cleanup test" else "Device test"))
        }
    }

    private fun parse(raw: String, limit: Int = 4) = HkHttps.read(raw.byteInputStream(), limit)

    @Test fun returnsStatusAndBoundedBodiesWithoutRedirectOrRetry() {
        for (status in listOf(200, 307, 401, 403, 408, 429, 503)) {
            val result = parse("HTTP/1.1 $status Test\r\nLocation: https://other.invalid\r\n" +
                "Content-Length: 4\r\nX-Request-ID: x\r\n\r\nabcd")
            assertEquals(status, result.status)
            assertEquals("x", result.header("x-request-id"))
            assertEquals("abcd", result.body.decodeToString())
        }
        assertEquals("abcd", parse("HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nab\r\n2\r\ncd\r\n0\r\n\r\n")
            .body.decodeToString())
        assertEquals(0, parse("HTTP/1.1 204 No Content\r\n\r\n").body.size)
    }

    @Test fun truncatedOversizedOrAmbiguousIsUnknown() {
        for (body in listOf("Content-Length: 4\r\n\r\na", "Content-Length: 5\r\n\r\nabcde",
            "Content-Length: 1\r\ncontent-length: 1\r\n\r\na", "Content-Length: 1\r\nTransfer-Encoding: chunked\r\n\r\n",
            "Transfer-Encoding: chunked\r\n\r\n5\r\nabcde\r\n0\r\n\r\n", "Transfer-Encoding: chunked\r\n\r\n1\r\na\r\n",
            "Content-Length: 0\r\nContent-Encoding: gzip\r\n\r\n", "Content-Length: 99999999999999\r\n\r\n",
            "X-Long: " + "a".repeat(65536), "\r\nabc")) {
            assertThrows(IOException::class.java) { parse("HTTP/1.1 200 OK\r\n$body") }
        }
    }
}
