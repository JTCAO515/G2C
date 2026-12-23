package cn.go2china.android.hk.trips

import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.journey.*
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonToken
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeParseException

/** In-app & local notification categories. No sharing consent implied. */
internal val tripKinds = linkedSetOf(Kind.closed_day, Kind.booking_release)
internal val REMINDER_CHINA_ZONE: ZoneId = ZoneId.of("Asia/Shanghai")

internal object ReminderContracts {
    const val CHANNEL_ID = "g2c_trip_reminders"
    const val CHANNEL_NAME_ZH = "行程与预约提醒"
    const val CHANNEL_NAME_EN = "Trip & booking reminders"
    const val ACTION_OPEN = "cn.go2china.android.action.OPEN_REMINDER"
    const val ACTION_FIRE = "cn.go2china.android.action.FIRE_REMINDER"
    const val EXTRA_PAYLOAD = "cn.go2china.android.extra.REMINDER_PAYLOAD"
    const val EXTRA_NOTIFICATION_ID = "cn.go2china.android.extra.REMINDER_INT_ID"
    const val DEEP_LINK_VERSION = "REMINDER-DEEPLINK.1"
    const val MAX_PENDING_PER_ACCOUNT = 60
    const val MAX_PAYLOAD_BYTES = 2048
}

internal enum class NotificationPermissionState {
    Granted, Denied, ChannelDisabled, Unavailable
}

internal enum class ReminderTargetType(val wire: String) {
    TripStop("trip_stop"), SightBooking("sight_booking");

    companion object {
        fun fromWire(value: String): ReminderTargetType? = entries.singleOrNull { it.wire == value }
    }
}

internal enum class ReminderRouteRejection(val zh: String, val en: String) {
    MalformedPayload("提醒链接无效，未跳转。", "Invalid reminder link. Navigation refused."),
    AccountMismatch("此提醒不属于当前账号，已拒绝跳转。", "This reminder belongs to another account. Navigation refused."),
    Muted("此类提醒已静音，未跳转。", "This reminder category is muted. Navigation refused."),
    Dismissed("此提醒已收起，未跳转。", "This reminder was dismissed. Navigation refused."),
    Expired("此提醒已过期，未跳转。", "This reminder has expired. Navigation refused."),
    StaleDay("提醒对应日期已过，未跳转。", "This reminder date has passed. Navigation refused."),
    TripMismatch("行程已变更或不是当前行程，未跳转。", "Trip changed or does not match. Navigation refused."),
    TargetNotFound("未找到对应的行程站点或景点规则。", "Matching stop or booking guide not found."),
    SessionInactive("当前会话已失效，请重新登录。", "Session inactive. Please sign in again."),
    UnsupportedKind("暂不支持该提醒类型跳转。", "Unsupported reminder type."),
}

internal sealed interface ScheduleOutcome {
    data class Scheduled(val id: String, val deepLink: ReminderDeepLink) : ScheduleOutcome
    data class Denied(val state: NotificationPermissionState) : ScheduleOutcome
    data object Muted : ScheduleOutcome
    data object Expired : ScheduleOutcome
    data object InvalidSession : ScheduleOutcome
    data object LimitReached : ScheduleOutcome
    data class Failed(val reason: String) : ScheduleOutcome
}

internal object ReminderIds {
    private val hex64 = Regex("[a-f0-9]{64}")

    fun accountHash(accountScope: String): String {
        require(accountScope.isNotBlank())
        return accountScope.encodeToByteArray().sha()
    }

    fun isAccountHash(value: String): Boolean = hex64.matches(value)

    fun forTripReminder(accountScope: String, reminderId: String): String {
        val acc = accountHash(accountScope)
        val suffix = reminderId.encodeToByteArray().sha().take(24)
        return "g2c.rem.${acc.take(16)}.t.$suffix"
    }

    fun forSightBooking(accountScope: String, sightId: String, visitDay: LocalDate): String {
        val acc = accountHash(accountScope)
        val suffix = "$sightId/$visitDay".encodeToByteArray().sha().take(24)
        return "g2c.rem.${acc.take(16)}.s.$suffix"
    }

    fun notificationIntId(scheduledId: String): Int {
        val digest = scheduledId.encodeToByteArray().sha()
        val first4 = digest.take(8).toLong(16)
        val positive = (first4 and 0x7FFF_FFFFL).toInt()
        return if (positive == 0) 1 else positive
    }
}

private val safeToken = Regex("[A-Za-z0-9._:-]{1,160}")

private fun String.isSafePayloadText(max: Int): Boolean =
    isNotBlank() && length <= max && none { it.isISOControl() || it in '\u202A'..'\u202E' || it in '\u2066'..'\u2069' }

private fun readStrictObject(raw: String): JsonObject? = try {
    if (raw.encodeToByteArray().size > ReminderContracts.MAX_PAYLOAD_BYTES) null
    else JsonReader(raw.reader()).use { reader ->
        reader.strictness = com.google.gson.Strictness.STRICT
        if (reader.peek() != JsonToken.BEGIN_OBJECT) return@use null
        val obj = JsonObject()
        reader.beginObject()
        while (reader.hasNext()) {
            val key = reader.nextName()
            if (obj.has(key)) return@use null
            when (reader.peek()) {
                JsonToken.STRING -> obj.addProperty(key, reader.nextString())
                JsonToken.NUMBER -> obj.addProperty(key, reader.nextString().toLong())
                JsonToken.NULL -> {
                    reader.nextNull()
                    obj.add(key, com.google.gson.JsonNull.INSTANCE)
                }
                else -> return@use null
            }
        }
        reader.endObject()
        if (reader.peek() != JsonToken.END_DOCUMENT) null else obj
    }
} catch (_: Exception) {
    null
}

/**
 * Validated deep-link payload for local reminder notifications.
 * Stores only the SHA-256 hash of accountScope so raw account identifiers never enter Intent extras.
 */
internal data class ReminderDeepLink(
    val accountScopeHash: String,
    val tripId: String,
    val dayIndex: Int,
    val stopId: String,
    val reminderId: String,
    val kind: Kind,
    val scheduledDay: LocalDate,
    val expiresAt: Instant,
    val tripVersion: Long? = null,
    val targetType: ReminderTargetType = ReminderTargetType.TripStop,
) {
    init {
        require(ReminderIds.isAccountHash(accountScopeHash))
        require(tripId.matches(safeToken))
        require(dayIndex in 1..366)
        require(stopId.matches(safeToken))
        require(reminderId.matches(safeToken))
        require(kind in tripKinds)
        require(tripVersion == null || tripVersion > 0)
    }

    fun matchesAccount(accountScope: String): Boolean =
        accountScope.isNotBlank() && accountScope.encodeToByteArray().sha() == accountScopeHash

    fun isExpired(now: Instant): Boolean = !expiresAt.isAfter(now)

    fun isStaleDay(now: Instant, zone: ZoneId = REMINDER_CHINA_ZONE): Boolean =
        now.atZone(zone).toLocalDate().isAfter(scheduledDay)

    fun encode(): String {
        val obj = JsonObject().apply {
            addProperty("version", ReminderContracts.DEEP_LINK_VERSION)
            addProperty("account_scope_hash", accountScopeHash)
            addProperty("trip_id", tripId)
            addProperty("day_index", dayIndex)
            addProperty("stop_id", stopId)
            addProperty("reminder_id", reminderId)
            addProperty("kind", kind.name)
            addProperty("scheduled_day", scheduledDay.toString())
            addProperty("expires_at", expiresAt.toString())
            addProperty("target_type", targetType.wire)
            if (tripVersion != null) addProperty("trip_version", tripVersion)
        }
        return obj.toString().also { require(it.encodeToByteArray().size <= ReminderContracts.MAX_PAYLOAD_BYTES) }
    }

    companion object {
        private val requiredKeys = setOf(
            "version", "account_scope_hash", "trip_id", "day_index", "stop_id",
            "reminder_id", "kind", "scheduled_day", "expires_at", "target_type",
        )

        fun create(
            accountScope: String,
            tripId: String,
            dayIndex: Int,
            stopId: String,
            reminderId: String,
            kind: Kind,
            scheduledDay: LocalDate,
            expiresAt: Instant,
            tripVersion: Long? = null,
            targetType: ReminderTargetType = ReminderTargetType.TripStop,
        ): ReminderDeepLink = ReminderDeepLink(
            accountScopeHash = ReminderIds.accountHash(accountScope),
            tripId = tripId,
            dayIndex = dayIndex,
            stopId = stopId,
            reminderId = reminderId,
            kind = kind,
            scheduledDay = scheduledDay,
            expiresAt = expiresAt,
            tripVersion = tripVersion,
            targetType = targetType,
        )

        fun decode(raw: String): ReminderDeepLink? {
            if (raw.isBlank()) return null
            val obj = readStrictObject(raw) ?: return null
            val keys = obj.keySet()
            if (!keys.containsAll(requiredKeys) || (keys - requiredKeys).any { it != "trip_version" }) return null
            return try {
                if (obj.get("version")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString != ReminderContracts.DEEP_LINK_VERSION) {
                    return null
                }
                fun str(k: String) = obj.get(k)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
                val accountHash = str("account_scope_hash") ?: return null
                val tripId = str("trip_id") ?: return null
                val dayIndexLong = obj.get("day_index")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong ?: return null
                if (dayIndexLong !in 1L..366L) return null
                val stopId = str("stop_id") ?: return null
                val reminderId = str("reminder_id") ?: return null
                val kind = Kind.entries.singleOrNull { it.name == str("kind") } ?: return null
                val scheduledDay = LocalDate.parse(str("scheduled_day") ?: return null)
                val expiresAt = Instant.parse(str("expires_at") ?: return null)
                val targetType = ReminderTargetType.fromWire(str("target_type") ?: return null) ?: return null
                val versionEl = obj.get("trip_version")
                val tripVersion = when {
                    versionEl == null || versionEl.isJsonNull -> null
                    versionEl.isJsonPrimitive && versionEl.asJsonPrimitive.isNumber -> versionEl.asLong.takeIf { it > 0 } ?: return null
                    else -> return null
                }
                ReminderDeepLink(
                    accountScopeHash = accountHash,
                    tripId = tripId,
                    dayIndex = dayIndexLong.toInt(),
                    stopId = stopId,
                    reminderId = reminderId,
                    kind = kind,
                    scheduledDay = scheduledDay,
                    expiresAt = expiresAt,
                    tripVersion = tripVersion,
                    targetType = targetType,
                )
            } catch (_: IllegalArgumentException) {
                null
            } catch (_: DateTimeParseException) {
                null
            } catch (_: JsonParseException) {
                null
            }
        }
    }
}

internal data class ScheduledReminder(
    val id: String,
    val accountScopeHash: String,
    val kind: Kind,
    val title: String,
    val body: String,
    val triggerAt: Instant,
    val expiresAt: Instant,
    val deepLink: ReminderDeepLink,
    val notificationIntId: Int = ReminderIds.notificationIntId(id),
) {
    init {
        require(id.matches(safeToken))
        require(ReminderIds.isAccountHash(accountScopeHash))
        require(accountScopeHash == deepLink.accountScopeHash)
        require(kind in tripKinds && kind == deepLink.kind)
        require(title.isSafePayloadText(120))
        require(body.isSafePayloadText(400))
        require(triggerAt <= expiresAt)
    }

    fun encode(): String {
        val obj = JsonObject().apply {
            addProperty("id", id)
            addProperty("account_scope_hash", accountScopeHash)
            addProperty("kind", kind.name)
            addProperty("title", title)
            addProperty("body", body)
            addProperty("trigger_at", triggerAt.toString())
            addProperty("expires_at", expiresAt.toString())
            addProperty("deep_link", deepLink.encode())
            addProperty("int_id", notificationIntId)
        }
        return obj.toString()
    }

    companion object {
        fun decode(raw: String): ScheduledReminder? {
            return try {
                val obj = readStrictObject(raw) ?: return null
                val id = obj.get("id")?.asString ?: return null
                val accountHash = obj.get("account_scope_hash")?.asString ?: return null
                val kind = Kind.entries.singleOrNull { it.name == obj.get("kind")?.asString } ?: return null
                val title = obj.get("title")?.asString ?: return null
                val body = obj.get("body")?.asString ?: return null
                val triggerAt = Instant.parse(obj.get("trigger_at")?.asString ?: return null)
                val expiresAt = Instant.parse(obj.get("expires_at")?.asString ?: return null)
                val deepLink = ReminderDeepLink.decode(obj.get("deep_link")?.asString ?: return null) ?: return null
                val intId = obj.get("int_id")?.asLong?.toInt() ?: ReminderIds.notificationIntId(id)
                if (intId <= 0) return null
                ScheduledReminder(id, accountHash, kind, title, body, triggerAt, expiresAt, deepLink, intId)
            } catch (_: Exception) {
                null
            }
        }
    }
}

internal interface ReminderNotificationScheduler {
    fun permissionState(): NotificationPermissionState
    fun schedule(item: ScheduledReminder, now: Instant, zone: ZoneId = REMINDER_CHINA_ZONE): ScheduleOutcome
    fun cancel(id: String, accountScope: String): Boolean
    fun cancelForKind(kind: Kind, accountScope: String): Int
    fun cancelAllForAccount(accountScope: String): Int
    fun pending(accountScope: String): List<ScheduledReminder>
    fun isScheduled(id: String, accountScope: String): Boolean = pending(accountScope).any { it.id == id }
    fun deliver(id: String, accountScope: String, now: Instant, zone: ZoneId = REMINDER_CHINA_ZONE): Boolean = false
}

/** Zero-permission in-memory scheduler used by hkProbe and JVM tests. */
internal class InMemoryReminderScheduler(
    var simulatedPermission: NotificationPermissionState = NotificationPermissionState.Granted,
) : ReminderNotificationScheduler {
    private val items = linkedMapOf<String, ScheduledReminder>()
    private val delivered = linkedSetOf<String>()

    @Synchronized
    override fun permissionState(): NotificationPermissionState = simulatedPermission

    @Synchronized
    override fun schedule(item: ScheduledReminder, now: Instant, zone: ZoneId): ScheduleOutcome {
        if (simulatedPermission != NotificationPermissionState.Granted) {
            return ScheduleOutcome.Denied(simulatedPermission)
        }
        if (item.deepLink.isExpired(now) || item.deepLink.isStaleDay(now, zone) || !item.expiresAt.isAfter(now)) {
            return ScheduleOutcome.Expired
        }
        val accountPending = items.values.filter { it.accountScopeHash == item.accountScopeHash }
        if (item.id !in items && accountPending.size >= ReminderContracts.MAX_PENDING_PER_ACCOUNT) {
            return ScheduleOutcome.LimitReached
        }
        items[item.id] = item
        return ScheduleOutcome.Scheduled(item.id, item.deepLink)
    }

    @Synchronized
    override fun cancel(id: String, accountScope: String): Boolean {
        if (accountScope.isBlank()) return false
        val hash = ReminderIds.accountHash(accountScope)
        val existing = items[id] ?: return false
        if (existing.accountScopeHash != hash) return false
        items.remove(id)
        delivered.remove(id)
        return true
    }

    @Synchronized
    override fun cancelForKind(kind: Kind, accountScope: String): Int {
        if (accountScope.isBlank()) return 0
        val hash = ReminderIds.accountHash(accountScope)
        val targets = items.values.filter { it.accountScopeHash == hash && it.kind == kind }.map { it.id }
        targets.forEach {
            items.remove(it)
            delivered.remove(it)
        }
        return targets.size
    }

    @Synchronized
    override fun cancelAllForAccount(accountScope: String): Int {
        if (accountScope.isBlank()) return 0
        val hash = ReminderIds.accountHash(accountScope)
        val targets = items.values.filter { it.accountScopeHash == hash }.map { it.id }
        targets.forEach {
            items.remove(it)
            delivered.remove(it)
        }
        return targets.size
    }

    @Synchronized
    override fun pending(accountScope: String): List<ScheduledReminder> {
        if (accountScope.isBlank()) return emptyList()
        val hash = ReminderIds.accountHash(accountScope)
        return items.values.filter { it.accountScopeHash == hash }
    }

    @Synchronized
    override fun deliver(id: String, accountScope: String, now: Instant, zone: ZoneId): Boolean {
        if (simulatedPermission != NotificationPermissionState.Granted || accountScope.isBlank()) return false
        val hash = ReminderIds.accountHash(accountScope)
        val item = items[id] ?: return false
        if (item.accountScopeHash != hash) return false
        if (item.deepLink.isExpired(now) || item.deepLink.isStaleDay(now, zone) || !item.expiresAt.isAfter(now)) {
            items.remove(id)
            return false
        }
        delivered.add(id)
        return true
    }

    @Synchronized
    fun deliveredIds(): Set<String> = delivered.toSet()

    @Synchronized
    fun reset() {
        items.clear()
        delivered.clear()
        simulatedPermission = NotificationPermissionState.Granted
    }
}

/** Shared zero-permission registry for hkProbe only. */
internal object ProbeReminderRegistry {
    val scheduler = InMemoryReminderScheduler()
    private var lastAccountHash: String? = null

    @Synchronized
    fun syncAccount(accountScope: String) {
        if (accountScope.isBlank()) return
        val next = ReminderIds.accountHash(accountScope)
        val previous = lastAccountHash
        if (previous != null && previous != next) {
            // Reset probe items belonging to the superseded account session.
            scheduler.reset()
        }
        lastAccountHash = next
    }
}

internal sealed interface ReminderRouteResult {
    data class Navigate(val target: ReminderTarget, val deepLink: ReminderDeepLink) : ReminderRouteResult
    data class OpenSightBooking(val sightId: String, val visitDay: LocalDate, val deepLink: ReminderDeepLink) : ReminderRouteResult
    data class Rejected(val reason: ReminderRouteRejection) : ReminderRouteResult {
        val detailZh get() = reason.zh
        val detailEn get() = reason.en
    }
}

/** Cold-start handoff queue holding only validated Go2China reminder payloads (mirrors TF105 LioReminderRoute). */
internal class ReminderRouteQueue {
    private var pendingPayload: String? = null

    @Synchronized
    fun enqueue(rawPayload: String): Boolean {
        if (ReminderDeepLink.decode(rawPayload) == null) return false
        pendingPayload = rawPayload
        return true
    }

    @Synchronized
    fun peek(): ReminderDeepLink? = pendingPayload?.let(ReminderDeepLink::decode)

    @Synchronized
    fun consume(): ReminderDeepLink? {
        val raw = pendingPayload ?: return null
        pendingPayload = null
        return ReminderDeepLink.decode(raw)
    }

    @Synchronized
    fun consumeRaw(): String? {
        val raw = pendingPayload ?: return null
        pendingPayload = null
        return raw
    }

    @Synchronized
    fun clear() {
        pendingPayload = null
    }

    companion object {
        val shared = ReminderRouteQueue()
    }
}

internal data class AlertChoices(
    val muted: Set<Kind> = emptySet(),
    val dismissed: Map<String, Instant> = emptyMap(),
) {
    val enabled get() = tripKinds - muted

    fun includes(record: Reminder, now: Instant) = record.kind in enabled && record.expires > now &&
        dismissed[record.dismissKey]?.isAfter(now) != true

    fun bytes(): ByteArray {
        val kinds = JsonObject()
        for (kind in tripKinds) kinds.addProperty(kind.name, kind in muted)
        val hidden = JsonObject()
        dismissed.forEach { (key, expires) -> hidden.addProperty(key, expires.toString()) }
        return data("muted" to kinds, "dismissed" to hidden).bytes()
    }

    companion object {
        fun decode(bytes: ByteArray): AlertChoices {
            val data = response(bytes)
            val kinds = data.field("muted").obj()
            val hidden = data.field("dismissed").obj()
            return AlertChoices(tripKinds.filter { kinds.flag(it.name) }.toSet(),
                hidden.keySet().associateWith { Instant.parse(hidden.text(it)) })
        }
    }
}

internal class ReminderTarget(val day: GuideDay, val stop: GuideStop)

/** Resolves a sight-booking deep link without needing an active TripGuide. */
internal fun resolveSightBookingDeepLink(
    rawPayload: String,
    currentScope: String,
    isCurrent: () -> Boolean,
    mutedKinds: Set<Kind>,
    dismissedIds: Map<String, Instant>,
    validSightIds: Set<String>,
    now: Instant,
    zone: ZoneId = REMINDER_CHINA_ZONE,
): ReminderRouteResult {
    if (!isCurrent() || currentScope.isBlank()) return ReminderRouteResult.Rejected(ReminderRouteRejection.SessionInactive)
    val link = ReminderDeepLink.decode(rawPayload) ?: return ReminderRouteResult.Rejected(ReminderRouteRejection.MalformedPayload)
    if (link.targetType != ReminderTargetType.SightBooking) return ReminderRouteResult.Rejected(ReminderRouteRejection.UnsupportedKind)
    if (!link.matchesAccount(currentScope)) return ReminderRouteResult.Rejected(ReminderRouteRejection.AccountMismatch)
    if (link.kind in mutedKinds) return ReminderRouteResult.Rejected(ReminderRouteRejection.Muted)
    if (dismissedIds[link.reminderId]?.isAfter(now) == true) return ReminderRouteResult.Rejected(ReminderRouteRejection.Dismissed)
    if (link.isExpired(now)) return ReminderRouteResult.Rejected(ReminderRouteRejection.Expired)
    if (link.isStaleDay(now, zone)) return ReminderRouteResult.Rejected(ReminderRouteRejection.StaleDay)
    if (link.stopId !in validSightIds) return ReminderRouteResult.Rejected(ReminderRouteRejection.TargetNotFound)
    return ReminderRouteResult.OpenSightBooking(link.stopId, link.scheduledDay, link)
}

/** A card is actionable only in the batch that was displayed, for the same live Journey. */
internal class TripAlerts(
    private val journey: Journey,
    private val vault: Roadbook,
    private val scheduler: ReminderNotificationScheduler? = null,
) {
    private var source: TripGuide? = null
    private var cards: List<Reminder> = emptyList()

    fun load(guide: TripGuide, language: String): List<Reminder> {
        require(journey.guide === guide)
        source = null
        cards = emptyList()
        val enabled = vault.alertChoices().enabled
        val result = guide.owner.tripReminders(guide, language, enabled)
        val latest = vault.alertChoices()
        guide.owner.active()
        require(journey.guide === guide)
        source = guide
        cards = result.filter { latest.includes(it, guide.owner.clock()) }
        return cards
    }

    fun target(record: Reminder): ReminderTarget {
        val guide = requireNotNull(source)
        guide.owner.active()
        require(journey.guide === guide && record in cards)
        require(vault.alertChoices().includes(record, guide.owner.clock()))
        return requireNotNull(guide.reminderTarget(record))
    }

    fun setMuted(kind: Kind, muted: Boolean, record: Reminder? = null): AlertChoices {
        if (record != null) target(record)
        val updated = vault.setMuted(kind, muted, record)
        if (muted) {
            val scope = source?.owner?.scope ?: journey.guide?.owner?.scope ?: record?.owner?.scope
            if (!scope.isNullOrBlank()) scheduler?.cancelForKind(kind, scope)
        }
        // Restoring a category never revives an old decision; a new read must supply it.
        cards = if (muted) cards.filterNot { it.kind == kind } else emptyList()
        return updated
    }

    fun dismiss(record: Reminder): AlertChoices {
        require(record.canDismiss)
        target(record)
        return vault.dismiss(record).also {
            cards = cards - record
            scheduler?.cancel(ReminderIds.forTripReminder(record.owner.scope, record.dismissKey), record.owner.scope)
        }
    }

    fun buildDeepLink(record: Reminder): ReminderDeepLink {
        val guide = requireNotNull(source)
        val target = target(record)
        return ReminderDeepLink.create(
            accountScope = guide.owner.scope,
            tripId = guide.revision.tripId,
            dayIndex = target.day.number,
            stopId = target.stop.id,
            reminderId = record.dismissKey,
            kind = record.kind,
            scheduledDay = record.day,
            expiresAt = record.expires,
            tripVersion = guide.revision.version,
            targetType = ReminderTargetType.TripStop,
        )
    }

    fun scheduleNotification(
        record: Reminder,
        language: String,
        triggerAt: Instant? = null,
        zone: ZoneId = REMINDER_CHINA_ZONE,
    ): ScheduleOutcome {
        val guide = source ?: return ScheduleOutcome.InvalidSession
        try {
            guide.owner.active()
        } catch (_: HkSessionLost) {
            return ScheduleOutcome.InvalidSession
        }
        if (journey.guide !== guide || record !in cards) return ScheduleOutcome.InvalidSession
        val now = guide.owner.clock()
        val choices = vault.alertChoices()
        if (record.kind in choices.muted) return ScheduleOutcome.Muted
        if (!choices.includes(record, now) || now.atZone(zone).toLocalDate().isAfter(record.day)) {
            return ScheduleOutcome.Expired
        }
        val activeScheduler = scheduler ?: return ScheduleOutcome.Failed("no_scheduler")
        val target = guide.reminderTarget(record) ?: return ScheduleOutcome.Expired
        val zh = language == "zh"
        val defaultTitle = if (record.kind == Kind.closed_day) {
            if (zh) "闭馆提醒" else "Closure reminder"
        } else {
            if (zh) "放票提醒" else "Ticket release reminder"
        }
        val title = (record.title?.takeIf { it.isNotBlank() } ?: defaultTitle).take(120)
        val body = (record.body?.takeIf { it.isNotBlank() } ?: "${record.day} · ${target.stop.name(zh)}").take(400)
        val link = buildDeepLink(record)
        val scheduledId = ReminderIds.forTripReminder(guide.owner.scope, record.dismissKey)
        val candidateTrigger = (triggerAt ?: now).coerceAtLeast(now)
        if (candidateTrigger > record.expires || !record.expires.isAfter(now)) return ScheduleOutcome.Expired
        val item = ScheduledReminder(
            id = scheduledId,
            accountScopeHash = link.accountScopeHash,
            kind = record.kind,
            title = title,
            body = body,
            triggerAt = candidateTrigger,
            expiresAt = record.expires,
            deepLink = link,
        )
        return activeScheduler.schedule(item, now, zone)
    }

    fun cancelNotification(record: Reminder): Boolean {
        val guide = source ?: return false
        return try {
            guide.owner.active()
            scheduler?.cancel(ReminderIds.forTripReminder(guide.owner.scope, record.dismissKey), guide.owner.scope) ?: false
        } catch (_: HkSessionLost) {
            false
        }
    }

    fun isNotificationScheduled(record: Reminder): Boolean {
        val guide = source ?: return false
        return try {
            guide.owner.active()
            scheduler?.isScheduled(ReminderIds.forTripReminder(guide.owner.scope, record.dismissKey), guide.owner.scope) ?: false
        } catch (_: HkSessionLost) {
            false
        }
    }

    fun cancelAccountNotifications(accountScope: String): Int {
        source = null
        cards = emptyList()
        return scheduler?.cancelAllForAccount(accountScope) ?: 0
    }

    fun resolveDeepLink(
        rawPayload: String,
        guide: TripGuide,
        zone: ZoneId = REMINDER_CHINA_ZONE,
    ): ReminderRouteResult {
        try {
            guide.owner.active()
        } catch (_: HkSessionLost) {
            return ReminderRouteResult.Rejected(ReminderRouteRejection.SessionInactive)
        }
        val link = ReminderDeepLink.decode(rawPayload)
            ?: return ReminderRouteResult.Rejected(ReminderRouteRejection.MalformedPayload)
        if (link.targetType != ReminderTargetType.TripStop) {
            return ReminderRouteResult.Rejected(ReminderRouteRejection.UnsupportedKind)
        }
        if (!link.matchesAccount(guide.owner.scope)) {
            return ReminderRouteResult.Rejected(ReminderRouteRejection.AccountMismatch)
        }
        if (link.kind !in tripKinds) {
            return ReminderRouteResult.Rejected(ReminderRouteRejection.UnsupportedKind)
        }
        val now = guide.owner.clock()
        val choices = vault.alertChoices()
        if (link.kind in choices.muted) {
            return ReminderRouteResult.Rejected(ReminderRouteRejection.Muted)
        }
        if (choices.dismissed[link.reminderId]?.isAfter(now) == true) {
            return ReminderRouteResult.Rejected(ReminderRouteRejection.Dismissed)
        }
        if (link.isExpired(now)) {
            return ReminderRouteResult.Rejected(ReminderRouteRejection.Expired)
        }
        if (link.isStaleDay(now, zone)) {
            return ReminderRouteResult.Rejected(ReminderRouteRejection.StaleDay)
        }
        if (link.tripId != guide.revision.tripId || (link.tripVersion != null && link.tripVersion != guide.revision.version)) {
            return ReminderRouteResult.Rejected(ReminderRouteRejection.TripMismatch)
        }
        val day = guide.days.singleOrNull { it.number == link.dayIndex && it.date == link.scheduledDay }
            ?: return ReminderRouteResult.Rejected(ReminderRouteRejection.TargetNotFound)
        val stop = day.stops.singleOrNull { it.id == link.stopId }
            ?: return ReminderRouteResult.Rejected(ReminderRouteRejection.TargetNotFound)
        return ReminderRouteResult.Navigate(ReminderTarget(day, stop), link)
    }
}
