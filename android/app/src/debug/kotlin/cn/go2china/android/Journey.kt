package cn.go2china.android

import java.util.UUID

enum class Owner { A, B }
enum class Scenario { Normal, Conflict, LostReply }
data class Trip(val version: Int = 1, val indoors: Boolean = false, val renamed: Boolean = false) {
    fun title(l: Language) = if (renamed) l("慢游北京三日", "Beijing at leisure") else l("北京三日游", "Three days in Beijing")
}

data class Proposal(val ref: String, val base: Trip, val expires: Long)
data class Receipt(val actionId: String, val committed: Trip)
data class Turn(val question: String, val answer: String, val mid: String? = null)

data class Journey(
    val trip: Trip = Trip(),
    val proposal: Proposal? = null,
    val unknown: String? = null,
    val receipt: Receipt? = null,
    val savedAt: Long? = null,
) {
    fun readBack(current: Trip, now: Long) = Journey(
        trip = current, savedAt = savedAt?.let { now },
    )
}

const val MAX_QUESTION = 400
const val HISTORY_LIMIT = 100

data class Account(
    val owner: Owner,
    val journey: Journey? = if (owner == Owner.A) Journey() else null,
    val turns: List<Turn> = emptyList(),
    val message: PendingMessage? = null,
) {
    private fun record(question: String, answer: String, state: Journey? = journey) =
        copy(journey = state, turns = (turns + Turn(question, answer)).takeLast(HISTORY_LIMIT))

    fun ask(input: String, l: Language, now: Long): Account {
        val question = input.trim()
        if (question.isEmpty() || question.length > MAX_QUESTION) return this
        val j = journey ?: return record(question, l(
            "这个模拟账号还没有行程。可以在「我的」切换账号。",
            "This demo account has no trip. You can switch accounts in Me.",
        ))
        val t = j.trip
        val text = question.lowercase()
        fun mentions(vararg words: String) = words.any { it in text }
        val indoor = mentions("室内", "首都博物馆", "indoor", "capital museum")
        val outdoor = mentions("北海", "户外", "beihai", "outdoor")
        val afternoon = Beijing.afternoon
        val dinner = Beijing.dinner
        val target = afternoon.label(l, !t.indoors)
        val answer = when {
            j.unknown != null -> l("上次修改结果未知，先核对原操作。", "Check the original request before continuing.")
            indoor && outdoor -> l("请只选一个下午目的地。", "Which single afternoon stop would you like?")
            indoor || outdoor -> when {
                j.proposal != null -> l("还有待处理的建议。请先确认或取消。", "Please confirm or cancel the open suggestion first.")
                indoor == t.indoors -> l("第 2 天已安排这个地点。", "That stop is already on day 2.")
                else -> {
                    val proposal = Proposal(UUID.randomUUID().toString(), t, now + 30 * 60 * 1000L)
                    return record(question, if (indoor) l(
                        "建议去$target，可以避雨。出发前请核实开放时间和预约情况。",
                        "I’d pick $target for shelter from the rain. Check hours and reservations before going.",
                    ) else l("可以改回$target，出发前留意天气。", "We can return to $target. Check the weather first."),
                        j.copy(proposal = proposal))
                }
            }
            mentions("酒店", "地址", "司机", "hotel", "driver", "address") -> l(
                "给司机看「${Beijing.hotel}，${Beijing.address}」。在工具箱保存路书即可离线出示。",
                "Show your driver “${Beijing.hotel}, ${Beijing.address}”. Save the roadbook in Toolkit for offline access.",
            )
            mentions("晚餐", "晚饭", "烤鸭", "dinner", "duck") ->
                l("第 2 天", "Day 2") + " · ${dinner.time}  ${dinner.label(l, t.indoors)}"
            mentions("明天", "第二天", "第2天", "下午", "行程", "tomorrow", "day 2", "afternoon", "itinerary") ->
                Beijing.stops.filter { it.day == 2 }.joinToString("\n") { "${it.time}  ${it.label(l, t.indoors)}" }
            else -> l("这是离线样例。我能查明天的安排、晚餐和酒店，也能建议更换下午的地点。",
                "This offline demo covers tomorrow’s stops, dinner, the hotel and a change of afternoon plans.")
        }
        return record(question, answer)
    }

    fun decide(displayed: Proposal, accept: Boolean, mode: Scenario, l: Language, now: Long): Account {
        val j = journey ?: return this
        if (j.proposal != displayed || j.unknown != null) return this
        if (!accept) return record("", l("已取消，行程不变。", "Cancelled. Your trip hasn’t changed."), j.copy(proposal = null))

        if (now >= displayed.expires) return record("", l(
            "建议已过期，行程不变。请重新提问。", "Suggestion expired. No change. Please ask again.",
        ), j.copy(proposal = null))

        // Simulate a competing title edit between preview and accept. Never apply an old diff.
        val latest = if (mode == Scenario.Conflict) j.trip.copy(version = j.trip.version + 1, renamed = !j.trip.renamed) else j.trip
        if (displayed.base != latest) return record("", l(
            "版本冲突，未应用修改。已读回 v${latest.version}，请重新提问。",
            "Version conflict. Change rejected. Reloaded v${latest.version}. Ask again.",
        ), j.readBack(latest, now))

        val result = Receipt("app-" + UUID.randomUUID(), latest.copy(version = latest.version + 1, indoors = !latest.indoors))
        val submitted = copy(journey = j.copy(proposal = null, unknown = result.actionId, receipt = result))
        return if (mode == Scenario.LostReply) submitted else submitted.checkAction(result.actionId, l, now)
    }

    // Local equivalent of reading an action by ID. A missing receipt is inconclusive.
    fun checkAction(id: String, l: Language, now: Long): Account {
        val j = journey ?: return this
        if (id != j.unknown || j.receipt?.actionId != id) return this
        val trip = j.receipt.committed
        val suffix = id.takeLast(8)
        val stop = Beijing.afternoon.label(l, trip.indoors)
        return record("", l(
            "已核对 v${trip.version}（…$suffix） · 14:00 $stop，18:30 烤鸭晚餐不变。",
            "Verified v${trip.version} (…$suffix) · 14:00 $stop. Peking duck dinner stays at 18:30.",
        ), j.readBack(trip, now))
    }

    fun saveRoadbook(now: Long): Account {
        val j = journey ?: return this
        if (j.unknown != null) return this
        return copy(journey = j.copy(savedAt = now))
    }
}
