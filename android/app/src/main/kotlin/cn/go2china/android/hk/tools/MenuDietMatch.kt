package cn.go2china.android.hk.tools

import cn.go2china.android.hk.me.Food

internal enum class MenuCertainty { LIKELY, POSSIBLE }
internal enum class MenuDietFlag { MAY_CONTAIN, CONFLICT, CHECK, UNVERIFIED }

private val meat = setOf("pork","beef","lamb","poultry","fish","shellfish")
private val halalQuestions = setOf("pork","beef","lamb","poultry","alcohol","animal_broth")

// MENU.1 describes typical preparation, not this kitchen's recipe. No outcome means "safe".
// Use only the validated spice and ingredient fields; never inspect names or translated prose.
internal fun Dish.dietFlag(food: Food): MenuDietFlag {
    fun graded(key: String) = when (contains[key]) {
        MenuCertainty.LIKELY -> MenuDietFlag.CONFLICT
        MenuCertainty.POSSIBLE -> MenuDietFlag.CHECK
        null -> MenuDietFlag.UNVERIFIED
    }
    fun allergy(key: String) = if (key in contains) MenuDietFlag.MAY_CONTAIN else MenuDietFlag.UNVERIFIED

    return when (food) {
        Food.NoSpicy -> when (spice) {
            2,3 -> MenuDietFlag.CONFLICT
            0 -> MenuDietFlag.UNVERIFIED
            else -> MenuDietFlag.CHECK // mild or unknown
        }
        Food.Halal -> when {
            contains["pork"] == MenuCertainty.LIKELY -> MenuDietFlag.CONFLICT
            halalQuestions.any { it in contains } -> MenuDietFlag.CHECK
            else -> MenuDietFlag.UNVERIFIED
        }
        Food.Vegetarian -> when {
            meat.any { contains[it] == MenuCertainty.LIKELY } -> MenuDietFlag.CONFLICT
            "animal_broth" in contains || meat.any { it in contains } -> MenuDietFlag.CHECK
            else -> MenuDietFlag.UNVERIFIED
        }
        Food.NoPork -> graded("pork")
        Food.NoBeef -> graded("beef")
        Food.NoAlcohol -> graded("alcohol")
        Food.NoCoriander -> if ("coriander" in contains) MenuDietFlag.CHECK else MenuDietFlag.UNVERIFIED
        Food.Peanut -> allergy("peanut")
        Food.Nuts -> if ("peanut" in contains) MenuDietFlag.MAY_CONTAIN else allergy("tree_nut")
        Food.Shellfish -> allergy("shellfish")
        Food.Fish -> allergy("fish")
        Food.Egg -> allergy("egg")
        Food.Milk -> allergy("dairy")
        Food.Wheat -> allergy("gluten")
        Food.Soy -> allergy("soy")
        Food.Sesame -> allergy("sesame")
    }
}

internal fun Dish.spiceLabel(zh: Boolean): String = when (spice) {
    0 -> if (zh) "辣度：不辣（0/3）" else "Spice: none (0/3)"
    1 -> if (zh) "辣度：微辣（1/3）" else "Spice: mild (1/3)"
    2 -> if (zh) "辣度：中辣（2/3）" else "Spice: medium (2/3)"
    3 -> if (zh) "辣度：重辣（3/3）" else "Spice: hot (3/3)"
    else -> if (zh) "辣度：未知" else "Spice: unknown"
}

internal fun Dish.dietNotice(flag: MenuDietFlag, foods: List<Food>, zh: Boolean): String {
    val labels = foods.map { food ->
        when {
            // TF105 also flags tree nuts for a peanut signal. Identify the actual signal,
            // rather than claiming tree nuts were detected. Gluten similarly does not identify wheat.
            flag == MenuDietFlag.MAY_CONTAIN && food == Food.Nuts && "tree_nut" !in contains ->
                if (zh) "花生（也请核实坚果）" else "peanuts (also check for tree nuts)"
            flag == MenuDietFlag.MAY_CONTAIN && food == Food.Wheat ->
                if (zh) "麸质（请核实小麦）" else "gluten (check for wheat)"
            food == Food.NoSpicy && spice == null -> if (zh) "辣度未知" else "unknown spice level"
            food == Food.NoSpicy && spice == 1 -> if (zh) "可能微辣" else "possibly mild chilli"
            food == Food.NoSpicy && spice in 2..3 -> if (zh) "可能中辣或很辣" else "possibly medium or hot"
            else -> if (zh) food.zh else food.en
        }
    }.joinToString(if (zh) "、" else ", ")
    return when (flag) {
        MenuDietFlag.MAY_CONTAIN -> if (zh) "可能含有$labels，请向店员确认。" else "May contain $labels. Check with staff."
        MenuDietFlag.CONFLICT -> if (zh) "可能与本餐选择冲突：$labels。请向店员确认。" else "Possible conflict · $labels. Check with staff."
        MenuDietFlag.CHECK -> if (zh) "请向店员核实：$labels。" else "Ask staff about $labels."
        MenuDietFlag.UNVERIFIED -> if (zh) "菜单无法确认是否符合这些要求，请另行核实：$labels。"
            else "The menu can’t verify these needs. Ask staff about $labels."
    }
}
