package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.HkClient
import java.io.File

// Called only after the traveller explicitly opens their local wallet for this meal.
// Project confirmed food selections only, never labels, other cards, account details or cloud memory.
internal class MenuDietCards(private val owner: HkClient,root: File) {
    private val store = WalletStore(owner,root,::walletKey)

    suspend fun readForThisMeal(): List<Set<Food>>? {
        if (!owner.isCurrent()) return null
        val wallet = localWallet { store.read() } ?: return null
        if (!owner.isCurrent()) return null
        return confirmedFoods(wallet)
    }

    companion object {
        internal fun confirmedFoods(wallet: Wallet): List<Set<Food>> =
            wallet.cards.filter { it.kind == CardKind.FOOD && it.confirmed }.map { it.foods.toSet() }
    }
}
