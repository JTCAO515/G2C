package cn.go2china.android.hk.tools

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.me.CardKind
import cn.go2china.android.hk.me.Food
import cn.go2china.android.hk.me.PocketCard
import java.util.UUID

// These are local display choices, never Form fields. There is no save, serialization or request here.
internal enum class MenuNote(val zh: String,val en: String) {
    LessChilli("请少放辣。","Less chilli, please."),
    NoScallion("请不要放葱。","No spring onion, please."),
    NoMsg("请不要放味精。","No MSG, please."),
    LessOil("请少放油。","Less oil, please."),
}

internal class MenuChoices(foods: Set<Food> = emptySet(),notes: Set<MenuNote> = emptySet()) {
    val foods = foods.toSet()
    val notes = notes.toSet()
    val empty get() = foods.isEmpty() && notes.isEmpty()

    fun toggle(food: Food) = MenuChoices(
        if (food in foods) foods - food else foods + food,
        if (food == Food.NoSpicy) notes - MenuNote.LessChilli else notes,
    )
    fun toggle(note: MenuNote) = MenuChoices(
        if (note == MenuNote.LessChilli) foods - Food.NoSpicy else foods,
        if (note in notes) notes - note else notes + note,
    )
}

internal class MenuReview(val order: MenuOrder,val choices: MenuChoices)
internal class StaffMenu(val chinese: String)

// One non-saveable session per menu. A review belongs to the exact selection and dish quantities.
internal class MenuDiet(private val owner: HkClient) {
    private val account = owner.scope
    var choices by mutableStateOf(MenuChoices())
        private set
    // Explicit opt-in wallet import state. Off by default and never inherited across image/account changes.
    var importedFromWallet by mutableStateOf(false)
        private set
    private var pending: MenuReview? = null

    fun current(client: HkClient) =
        client === owner && account.isNotBlank() && client.scope == account && client.isCurrent()

    fun choose(client: HkClient,next: MenuChoices) {
        cancel()
        importedFromWallet = false
        choices = if (current(client)) next else MenuChoices()
    }

    /** Only called after explicit user consent to open My Cards and confirm a single food card for this meal. */
    fun importFromWallet(client: HkClient,foods: Set<Food>): Boolean {
        cancel()
        if (!current(client) || foods.isEmpty()) {
            clear()
            return false
        }
        choices = MenuChoices(foods.toSet())
        importedFromWallet = true
        return true
    }

    fun clear() {
        cancel()
        importedFromWallet = false
        choices = MenuChoices()
    }

    fun cancel() { pending = null }

    fun review(client: HkClient,order: MenuOrder): MenuReview? {
        cancel()
        if (!current(client) || choices.empty || order.empty) return null
        return MenuReview(order,choices).also { pending = it }
    }

    fun confirm(client: HkClient,order: MenuOrder,review: MenuReview): StaffMenu? {
        val original = pending
        cancel()
        if (review !== original || !current(client) || order !== review.order || choices !== review.choices) return null
        val lines = mutableListOf(order.chinese)
        if (choices.foods.isNotEmpty()) {
            // Reuse the approved Chinese staff copy. No title, wallet identifier or profile is projected.
            val face = PocketCard(UUID.randomUUID().toString(),CardKind.FOOD,"","","","",choices.foods,true).face()
            lines.add(face.zh)
        }
        lines += MenuNote.entries.filter { it in choices.notes }.map { it.zh }
        return StaffMenu(lines.joinToString("\n\n"))
    }
}
