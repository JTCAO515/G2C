package cn.go2china.android.hk.auth

import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.field
import cn.go2china.android.journey.obj
import cn.go2china.android.journey.response
import cn.go2china.android.journey.text
import com.google.gson.JsonObject
import java.io.IOException
import java.time.Instant
import java.time.format.DateTimeParseException
import java.util.Base64
import java.util.UUID

internal const val OPTIONS = "/v2/account-signin-options"
internal const val CHALLENGE = "/v2/account-email-challenges"
internal const val NONCES = "/v2/account-signin-nonces"
internal const val SESSIONS = "/v2/account-sessions"
internal const val INVITE = "/v2/demo-invite-sessions"
internal const val INVITE_VERSION = "DEMO-invite-session.2"
internal const val FORMAL_VERSION = "ACCOUNT-session.1"
internal const val RENEW = "/v2/demo-session-renewals"
internal val providers = setOf("apple", "google")
internal val jwtShape = Regex("[A-Za-z0-9_-]+[.][A-Za-z0-9_-]+[.][A-Za-z0-9_-]+")

internal enum class AuthResult {
    READY, OFF, CHECK_EMAIL, LINK, SIGNED_IN, RENEWED, UNCHANGED, TOO_EARLY, EXPIRED, BUSY,
    INPUT, DENIED, INVITE_DENIED, CLOSED, UNAVAILABLE, THROTTLED, UNKNOWN, LENGTH, COMMON, EMAIL, CANCELLED
}

internal class AuthFailure(val result: AuthResult) : IOException()
internal fun input(valid: Boolean) {
    if (!valid) throw AuthFailure(AuthResult.INPUT)
}

internal fun address(raw: String): String {
    val email = raw.trim()
    val domain = email.substringAfter('@', "")
    input(email.toByteArray().size in 1..254 && email.count { it == '@' } == 1 && !email.startsWith('@') &&
        '.' in domain && !domain.startsWith('.') && !domain.endsWith('.') &&
        email.none { it.isWhitespace() || it.isISOControl() || it.isSurrogate() })
    return email
}

internal fun passwordInput(value: String): String {
    input(value.codePointCount(0, value.length) in 1..256 && Charsets.UTF_8.newEncoder().canEncode(value))
    return value
}

internal fun invitation(code: String, consent: Boolean): HkRequest {
    input(consent && code.matches(Regex("D1-[a-z0-9]{12}[.][A-Za-z0-9_-]{22}|(?:G2C|CJ_Tester)@(?:0[1-9]|[1-9][0-9])")))
    val body = JsonObject().apply {
        addProperty("version", INVITE_VERSION)
        addProperty("invite_code", code)
        addProperty("consent", consent)
    }
    return HkRequest("POST", INVITE, body.toString().toByteArray(), "application/json",
        mapOf("Accept" to "application/json"), 512, 65536, HkAuth.Public)
}

internal fun accountRequest(path: String, vararg fields: Pair<String, String>): HkRequest {
    val version = when (path) {
        OPTIONS -> null
        NONCES -> "ACCOUNT-signin-nonce.1"
        CHALLENGE -> "ACCOUNT-email-challenge.1"
        SESSIONS -> "ACCOUNT-signin.1"
        RENEW -> "DEMO-session-renewal.1"
        else -> error("Unsupported account request")
    }
    val limit = when {
        path == RENEW -> 512
        fields.any { it.first == "password" } -> 8192
        else -> 4096
    }
    val bytes = version?.let {
        val json = JsonObject()
        json.addProperty("version", it)
        fields.forEach { (name, value) -> json.addProperty(name, value) }
        json.toString().toByteArray().also { body -> input(body.size <= limit) }
    }
    return HkRequest(
        if (bytes == null) "GET" else "POST", path, bytes, bytes?.let { "application/json" },
        mapOf("Accept" to "application/json"), limit, 65536,
        if (path == RENEW) HkAuth.Session else HkAuth.Public
    )
}

internal class Grant(val version: String, val subject: String, val token: String, val expires: Instant, val issued: Long)
internal class Challenge(val id: String, val expires: Instant, val mode: String)

internal fun JsonObject.exact(version: String, vararg fields: String) {
    require(keySet() == fields.toSet() + "version" && text("version") == version)
}

internal fun JsonObject.methods(): List<String> {
    exact("ACCOUNT-signin-options.1", "methods")
    val values = field("methods")
    require(values.isJsonArray && values.asJsonArray.size() <= 4)
    val names = values.asJsonArray.map {
        require(it.isJsonPrimitive && it.asJsonPrimitive.isString)
        it.asString
    }
    require(names == listOf("apple", "google", "email", "password").filter { it in names })
    return names
}

private fun JsonObject.expiration(now: Instant, maximum: Long): Instant {
    val raw = text("expires_at")
    require(raw.endsWith('Z'))
    val expires = try {
        Instant.parse(raw)
    } catch (_: DateTimeParseException) {
        throw IllegalArgumentException("Invalid expiration")
    }
    require(expires > now && expires <= now.plusSeconds(maximum))
    return expires
}

internal fun JsonObject.challenge(mode: String, now: Instant): Challenge {
    val key = if (mode in providers) "nonce_id" else "challenge_id"
    val id = text(key)
    require(id.matches(Regex("[A-Za-z0-9_-]{22,64}")))
    return Challenge(id, expiration(now, 600), mode)
}

private fun JsonObject.seconds(name: String): Long {
    val value = field(name)
    require(value.isJsonPrimitive && value.asJsonPrimitive.isNumber)
    return value.asString.toLong()
}

// The HK signer verifies credentials. These checks bind the HTTPS grant to its account and lifetime.
// No caller-supplied token or cached grant can enter this path.
internal fun JsonObject.grant(now: Instant, version: String): Grant {
    exact(version, "access_token", "subject", "expires_at")
    val subject = text("subject")
    val token = text("access_token")
    require(subject.matches(Regex("m4-synthetic-demo-[a-z0-9]{12}")))
    require(token.length <= 4096 && token.matches(jwtShape))
    val expires = expiration(now, 7 * 86400L)
    val parts = token.split('.')
    val decoder = Base64.getUrlDecoder()
    val header = response(decoder.decode(parts[0]))
    require(header.text("alg") == "RS256" && header.text("kid") == "local-dev")
    val claims = response(decoder.decode(parts[1]))
    require(claims.text("iss") == "https://local.g2c.invalid" && claims.text("aud") == "g2c-local")
    require(claims.text("sub") == subject && Instant.ofEpochSecond(expires.epochSecond) == expires &&
        claims.seconds("exp") == expires.epochSecond)
    val issued = claims.seconds("iat")
    require(issued in (expires.epochSecond - 7 * 86400L)..now.epochSecond && claims.seconds("nbf") == issued)
    return Grant(version, subject, token, expires, issued)
}

internal fun HkResponse.answer(path: String, method: String? = null): JsonObject {
    require(header("Content-Type")?.substringBefore(';')?.trim().equals("application/json", true))
    require(body.size in 1..65536)
    val obj = response(body)
    if (status == (if (path == CHALLENGE) 202 else 200)) return obj
    val trace = obj.text("request_id")
    require(UUID.fromString(trace).toString() == trace && header("X-Request-ID") == trace)
    val error = obj.field("error").obj()
    val code = error.text("code")
    require(error.text("recovery") == "do_not_retry")
    val unavailable = when (path) {
        RENEW -> "DEMO_SESSION_UNAVAILABLE"
        INVITE -> "DEMO_LOGIN_UNAVAILABLE"
        else -> "ACCOUNT_SIGNIN_UNAVAILABLE"
    }
    if (status == 503 && code == unavailable) {
        val throttled = if (path == INVITE) error.text("outcome") == "failed" && error.text("category") == "access"
            else error.text("outcome") == "unknown" && error.text("category") == "dependency"
        if (throttled &&
            header("Retry-After")?.toIntOrNull()?.let { it > 0 } == true) throw AuthFailure(AuthResult.THROTTLED)
        throw AuthFailure(if (path == OPTIONS) AuthResult.UNAVAILABLE else AuthResult.UNKNOWN)
    }
    require(error.text("outcome") == "failed")
    val result = when {
        status == 400 && code == "INVALID_INPUT" -> AuthResult.INPUT
        status == 400 && method == "password-setup" && code == "ACCOUNT_PASSWORD_REJECTED" ->
            when (obj.text("password_rule")) {
                "length" -> AuthResult.LENGTH
                "common" -> AuthResult.COMMON
                "email" -> AuthResult.EMAIL
                else -> AuthResult.UNKNOWN
            }
        status == 401 && path == INVITE && code == "DEMO_INVITE_DENIED" -> AuthResult.INVITE_DENIED
        status == 401 && path == SESSIONS && code == "ACCOUNT_SIGNIN_DENIED" -> AuthResult.DENIED
        status == 403 && path == SESSIONS && code == "ACCOUNT_SIGNIN_NOT_OPEN" -> AuthResult.CLOSED
        status == 409 && method in providers && code == "ACCOUNT_LINK_REQUIRED" -> return obj
        else -> AuthResult.UNKNOWN
    }
    throw AuthFailure(result)
}
