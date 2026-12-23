package cn.go2china.android

import cn.go2china.android.hk.core.HkRequest
import cn.go2china.android.hk.core.HkResponse
import cn.go2china.android.journey.*
import com.google.gson.*
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import cn.go2china.android.hk.lio.digest
import java.util.Base64

internal data class ProbeArrival(val tripId: String, val day: LocalDate, val verifiedAt: Instant, val expiresAt: Instant)

// Each instance belongs to one offline login. No reads from, or writes to, a real account.
internal class ProbeTrips(private val mode: ProbeMode = ProbeMode.Beijing) {
    private val dated = when (mode) {
        ProbeMode.Today, ProbeMode.Upcoming, ProbeMode.History, ProbeMode.Completed,
        ProbeMode.Progress, ProbeMode.Recovery,
        ProbeMode.Arrived, ProbeMode.PreArrival, ProbeMode.Recap -> datedJourney(mode)
        else -> null
    }
    var arrival: ProbeArrival? = null
        private set
    private val example = probeExample("journey.json")
    private val expiry = Instant.ofEpochSecond(Instant.now().epochSecond + 1800)
    private val active = example["current"].asJsonObject
    private val proposal = active["proposals"].asJsonArray.single().obj().apply {
        addProperty("expires_at", expiry.toString())
    }
    private val journeyId = active["journey"].obj().text("journey_id")
    private var advanced = false
    private var acceptHash: String? = null
    private var imported = false
    private var issued: JsonObject? = null
    private val actions = mutableMapOf<String, JsonObject>()
    private val current get() = dated ?: if (advanced) example["saved"].obj() else active
    private val trip get() = current["trip"].obj()
    private val manual = ManualRecord()

    // Same projection as the 105 rich_card reader, bound to this client's dated
    // v7 detail. The summary never adds a hotel address or coordinates.
    fun chatCard(): JsonObject {
        val content = trip["content"].obj()
        val days = JsonArray()
        for (source in content["days"].asJsonArray) {
            days.add(JsonObject().apply {
                add("day_index", source.obj()["day_index"])
                add("date", source.obj()["date"])
                add("items", JsonArray())
            })
        }
        for (source in content["items"].asJsonArray) {
            val item = source.obj()
            val schedule = item["schedule"].obj()
            val start = schedule["start"].obj()
            val day = days[start["day_index"].asInt - 1].obj()
            val label = item.text("text")
            val unconfirmed = item["place"].obj().text("state") == "unconfirmed"
            day["items"].asJsonArray.add(JsonObject().apply {
                add("item_id", item["id"])
                addProperty("label", if (unconfirmed) "Unconfirmed place: $label" else label)
                add("start_time", start["time"].obj()["value"])
                add("end_time", schedule["end"].obj()["time"].obj()["value"])
                add("fixed", item["fixed"].obj()["value"])
            })
        }
        return JsonObject().apply {
            addProperty("version", "LIO-trip-card.3")
            add("trip_id", trip["trip_id"])
            add("trip_version", trip["version"])
            add("content_sha256", trip["content_sha256"])
            for (name in listOf("content_version", "title", "calendar", "date_checks")) add(name, content[name])
            add("days", days)
        }
    }

    fun reply(request: HkRequest): HkResponse? {
        val path = request.path
        val route = request.method + " " + path
        return when {
            path.startsWith("/v1/needs") -> manual.reply(request)
            route == "GET /v1/journey" -> {
                // Only the explicit arrived fixture certifies presence. A dated trip alone is not evidence.
                if (mode == ProbeMode.Arrived && arrival == null) {
                    val event = current["facts"].obj()["fields"].obj()["arrival"].obj()
                    val day = LocalDate.parse(event["date"].obj().text("value"))
                    val zone = ZoneId.systemDefault()
                    val verified = Instant.now()
                    if (day == verified.atZone(zone).toLocalDate() && event["place"].obj().text("state") == "known") {
                        arrival = ProbeArrival(trip.text("trip_id"), day, verified, day.plusDays(1).atStartOfDay(zone).toInstant())
                    }
                }
                probeReply(current)
            }
            dated != null && route.startsWith("POST /v1/journey/") -> null
            dated != null && route.startsWith("GET /v1/trip-reminders?trip_id=${trip.text("trip_id")}&") ->
                reminders(path)
            route == "GET /v3/trip-structured-list?limit=20" -> {
                val content = trip["content"].obj()
                val summary = trip.deepCopy().apply {
                    remove("content")
                    remove("origins")
                    for (key in listOf("content_version", "title", "calendar")) add(key, content[key])
                    addProperty("day_count", content["days"].asJsonArray.size())
                }
                probeReply(structured().apply {
                    add("trips", JsonArray().apply { add(summary) })
                    add("next_after", JsonNull.INSTANCE)
                })
            }
            route == "GET /v7/trip-structured?trip_id=${trip.text("trip_id")}" ->
                probeReply(structured().apply { add("trip", trip.deepCopy().apply { remove("origins") }) })
            route == "GET /v4/lio/trip/place-checks?trip_id=synthetic-s4-trip" ->
                probeReply(probeJson("""{"version":"LIO-place-check.1","trip_id":"synthetic-s4-trip","trip_version":null,"checks":[]}"""))
            route == "GET /v4/lio/trip/place-checks?trip_id=${trip.text("trip_id")}" -> {
                val checks = probeExample("lio-place-check-examples.1.json")["valid"].asJsonArray
                    .map { it.obj() }.first { it.text("kind") == "response" }["value"].obj()
                if (dated != null) {
                    val rows = JsonArray()
                    for (item in trip["content"].obj()["items"].asJsonArray) {
                        val place = item.obj()["place"].obj()
                        if (place.text("state") != "matched") continue
                        val check = probeJson("""{"state":"matched","provider":"amap","checked_at":"2026-12-02T00:00:00Z"}""")
                        check.add("name", place["name_zh"])
                        for (field in listOf("amap_id", "coordinate", "address")) check.add(field, place[field])
                        rows.add(JsonObject().apply {
                            add("item_id", item.obj()["id"])
                            add("trip_version", trip["version"])
                            add("place_check", check)
                        })
                    }
                    checks.add("trip_id", trip["trip_id"])
                    checks.add("trip_version", trip["version"])
                    checks.add("checks", rows)
                    return probeReply(checks)
                }
                val row = checks["checks"].asJsonArray.first().obj()
                row.addProperty("item_id", trip["content"].obj()["items"].asJsonArray.first().obj().text("id"))
                row.add("trip_version", trip["version"])
                checks.add("trip_id", trip["trip_id"])
                checks.add("trip_version", trip["version"])
                checks.add("checks", JsonArray().apply { add(row) })
                probeReply(checks)
            }
            route.startsWith("GET /v1/journey/actions?id=") -> actions[path.substringAfter("=")]?.let(::probeReply)
            route == "POST /v1/journey/proposals/confirmation" -> {
                val body = response(requireNotNull(request.body))
                validateSelection(body)
                val until = minOf(Instant.ofEpochSecond(Instant.now().epochSecond + 300), expiry)
                val result = example["issued"].obj().deepCopy()
                result.addProperty("expires_at", until.toString())
                // Retain the inert fixture MAC. It has no authority beyond this instance.
                result.addProperty("confirmation", "jc1.${until.epochSecond}." +
                    result.text("confirmation").substringAfter("jc1.").substringAfter('.'))
                issued = result
                probeReply(result)
            }
            route == "POST /v1/journey/proposals/accept" -> {
                val raw = requireNotNull(request.body)
                val body = response(raw)
                val id = body.text("client_action_id")
                val hash = digest(raw)
                actions[id]?.let { prior ->
                    return if (hash == acceptHash) probeReply(prior) else probeReply(refused(id, "id_reused"))
                }
                validateSelection(body)
                val review = requireNotNull(issued)
                require(review.expiry() > Instant.now() && body.text("confirmation") == review.text("confirmation"))
                // Only after explicit confirmation, M simulates a different writer winning
                // the race. The third revision is the other device's, never our receipt.
                val conflict = mode == ProbeMode.Conflict
                if (conflict) {
                    val other = probeExample("tf105-journey-variants.json")["conflict"].obj()
                    example["saved"].obj().add("trip", other)
                }
                val receipt = if (conflict) refused(id, "stale")
                    else example["receipt"].obj().deepCopy().apply { addProperty("action_id", id) }
                actions[id] = receipt
                acceptHash = hash
                advanced = true
                probeReply(receipt)
            }
            route == "POST /v1/journey/device-import" -> importParty(response(requireNotNull(request.body)))
            else -> null
        }
    }

    private fun refused(id: String, reason: String) =
        probeJson("""{"state":"not_saved","trip":null,"needs_version":null,"diff":[],"summary":""}""").apply {
            addProperty("action_id", id)
            addProperty("reason", reason)
        }

    private fun reminders(path: String): HkResponse? {
        val entries = path.substringAfter('?').split('&')
        val query = entries.associate { it.substringBefore('=') to it.substringAfter('=') }
        val locale = query["language"]
        val kinds = query["kinds"].orEmpty().split(',')
        if (entries.size != 4 || query.size != 4 || query["version"] != "TRIP-REMINDERS.2" ||
            locale !in setOf("zh", "en") || kinds.distinct().size != kinds.size ||
            kinds.any { it != "booking_release" && it != "closed_day" }) return null
        val records = JsonArray()
        if ("booking_release" in kinds) {
            records.add(booking(3, locale == "zh"))
            // A's day 1 is over. Keep a second, correctly bound record to test expiry filtering.
            if (mode == ProbeMode.Today) records.add(booking(1, locale == "zh"))
        }
        return probeReply(JsonObject().apply {
            addProperty("version", "TRIP-REMINDERS.2")
            add("trip_id", trip["trip_id"])
            add("trip_version", trip["version"])
            add("triggers", records)
        })
    }

    private fun booking(index: Int, zh: Boolean): JsonObject {
        val content = trip["content"].obj()
        val day = content["days"].asJsonArray[index - 1].obj().text("date")
        val item = content["items"].asJsonArray.first {
            it.obj()["schedule"].obj()["start"].obj()["day_index"].asInt == index
        }.obj()
        val key = item.text("id")
        val release = LocalDate.parse(day).minusDays(14)
        val trigger = probeJson("""{"version":"REMINDER-TRIGGER.1","kind":"booking_release","subject":{"trip_id":"${trip.text("trip_id")}","item_id":"$key","key":"$key"},"day":"$day","level":"notify","fire_at":null,"facts":{"visit_day":"$day","window_days":14,"first_day":"$release","opens_at":null},"sources":[{"title":"Offline sample / 离线示例","url":"https://example.invalid/booking","checked_at":"$release"}],"proposal":["dismiss","mute_kind"],"dedupe_key":"booking_release:$key:$day","expires_at":"${day}T23:59:59+08:00"}""")
        trigger.add("text", JsonObject().apply {
            addProperty("language", if (zh) "zh" else "en")
            addProperty("by", "template")
            add("actions", JsonArray().apply {
                for ((action, label) in listOf("dismiss" to if (zh) "知道了" else "Got it",
                    "mute_kind" to if (zh) "这类不再提醒" else "Not this kind again")) {
                    add(JsonObject().apply { addProperty("action", action); addProperty("label", label) })
                }
            })
            addProperty("title", if (index == 3) {
                if (zh) "核对长城门票" else "Check Great Wall tickets"
            } else if (zh) "核对故宫门票" else "Check Palace Museum tickets")
            addProperty("body", if (zh) "出发前查看预约要求和余票。" else "Check reservations and availability before leaving.")
        })
        return trigger
    }

    private fun structured() = JsonObject().apply {
        addProperty("version", "TRIP-structured-read.3")
        addProperty("request_id", PROBE_TRACE)
    }

    private fun validateSelection(body: JsonObject) {
        require(!advanced && Instant.now() < expiry && body.text("journey_id") == journeyId)
        require(body.text("proposal_ref") == proposal.text("proposal_ref") && body["op_ids"].toString() == "[0]")
    }

    private fun importParty(body: JsonObject): HkResponse {
        if (imported) return probeError(409, "already_imported")
        val id = body.text("client_action_id")
        require(id !in actions && body.text("journey_id") == journeyId && body["consent"] == JsonPrimitive(true))
        require(body["expected_needs_version"].toString() == "0")
        val op = body.field("ops").asJsonArray.single().obj()
        require(op.text("op") == "set_fact" && op.text("field") == "party_size")
        val party = op.field("value").obj()
        require(party.text("state") == "known" && party["value"].toString().toInt() in 1..100000)
        val stamp = Instant.now().truncatedTo(java.time.temporal.ChronoUnit.SECONDS).toString()
        val result = probeJson("""{"state":"saved","reason":null,"trip":null,"needs_version":1,"summary":"Party size","diff":[{"op":0,"kind":"set_fact","item":"party_size","before":null,"marks":[]}]}""")
        result.addProperty("device_import_at", stamp)
        result.addProperty("action_id", id)
        result["diff"].asJsonArray.single().obj().add("after", party)
        for (key in listOf("current", "saved")) {
            val facts = example[key].obj()["facts"].obj()
            facts.addProperty("needs_version", 1)
            facts["fields"].obj().add("party_size", party)
        }
        imported = true
        actions[id] = result
        return probeReply(result)
    }
}

private class ManualRecord {
    private val revisions = mutableListOf<JsonObject>()
    private val receipts = mutableMapOf<String, JsonObject>()
    private val key = "manual-trip"

    init {
        append("""{"needs_id":"manual-trip","expected_version":0,"action_id":"old","source":{"kind":"manual","text":"2"},"changes":{"party_size":{"state":"known","value":2}}}""".encodeToByteArray())
    }

    private fun append(bytes: ByteArray) {
        val input = response(bytes)
        val action = input.text("action_id")
        require(input.text("needs_id") == key && action !in receipts)
        require(input["expected_version"].toString().toInt() == revisions.size)
        val fields = input.field("changes").obj()
        val party = fields.field("party_size").obj()
        require(fields.size() == 1 && party.text("state") == "known" && party["value"].toString().toInt() in 1..100000)
        val version = revisions.size + 1
        val encoder = Base64.getEncoder()
        revisions += JsonObject().apply {
            addProperty("needs_id", key)
            addProperty("version", version)
            addProperty("action_id", action)
            addProperty("source_kind", "user_provided")
            add("fields", fields)
            addProperty("original_input_utf8_base64", encoder.encodeToString(bytes))
            addProperty("content_utf8_base64", encoder.encodeToString(fields.toString().encodeToByteArray()))
        }
        receipts[action] = JsonObject().apply {
            addProperty("operation", "manual_patch")
            addProperty("action_id", action)
            addProperty("needs_id", key)
            addProperty("version", version)
        }
    }

    fun reply(request: HkRequest): HkResponse? {
        val route = request.method + " " + request.path
        val result = JsonObject().apply { addProperty("request_id", PROBE_TRACE) }
        when {
            route == "GET /v1/needs?needs_id=$key" -> result.add("needs", revisions.last().deepCopy().apply {
                remove("action_id")
                remove("original_input_utf8_base64")
            })
            route.startsWith("GET /v1/needs-revisions?needs_id=$key&version=") -> {
                val version = route.substringAfterLast('=').toInt()
                result.add("revision", revisions.getOrNull(version - 1))
            }
            route == "POST /v1/needs-actions" -> {
                val bytes = requireNotNull(request.body)
                append(bytes)
                // Only the first simulated edit loses its receipt. Recovery is by GET.
                if (revisions.size == 2) return probeError(503, "NEEDS_OUTCOME_UNKNOWN")
                result.add("receipt", receipts.getValue(response(bytes).text("action_id")))
            }
            route.startsWith("GET /v1/needs-action-receipts?action_id=") ->
                result.add("receipt", receipts[route.substringAfterLast('=')])
            else -> return null
        }
        return probeReply(result)
    }
}

// The calendar moves with the demo device. Keep the canonical content and its revision together.
private fun datedJourney(mode: ProbeMode): JsonObject {
    val sample = if (mode == ProbeMode.Upcoming || mode == ProbeMode.History) "upcoming" else "today"
    val root = probeExample("tf105-traveler.json")[sample].obj()
    val trip = root["trip"].obj()
    val content = trip["content"].obj()
    val today = LocalDate.now()
    val first = when (mode) {
        ProbeMode.Today, ProbeMode.Progress, ProbeMode.Recovery -> today.minusDays(1)
        ProbeMode.Upcoming, ProbeMode.History -> today.plusDays(10)
        ProbeMode.Completed -> today.minusDays(10)
        ProbeMode.Recap -> recapStart
        ProbeMode.Arrived -> today
        ProbeMode.PreArrival -> today.plusDays(1)
        else -> error("Not a dated scene")
    }
    if (mode == ProbeMode.Arrived || mode == ProbeMode.PreArrival) {
        val event = probeJson("""{"date":{"state":"known","value":"$first"},"time":{"state":"known","value":"00:00"},"timezone":{"state":"known","value":"Asia/Shanghai"},"place":{"state":"known","value":"北京首都国际机场"}}""")
        root["facts"].obj()["fields"].obj().add("arrival", event)
    }
    content["calendar"].obj().addProperty("start_date", first.toString())
    content["days"].asJsonArray.forEachIndexed { index, d ->
        d.obj().addProperty("date", first.plusDays(index.toLong()).toString())
    }
    trip.addProperty("content_sha256", digest(content.toString().encodeToByteArray()))
    return root
}
