package cn.go2china.android.hk.tools

/** Local EAN-13 only. A scan never resolves to a URL, product, price or payment action. */
internal object ShopBarcode {
    private val left = listOf("0001101", "0011001", "0010011", "0111101", "0100011",
        "0110001", "0101111", "0111011", "0110111", "0001011")
    private val right = left.map { code -> code.map { if (it == '1') '0' else '1' }.joinToString("") }
    private val even = right.map(String::reversed)
    private val parity = listOf("LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG",
        "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL")

    private fun decode(bits: String): String? {
        if (!bits.startsWith("101") || !bits.endsWith("101") || bits.substring(45, 50) != "01010") return null
        val digits = IntArray(13)
        val group = StringBuilder()
        for (i in 0..5) {
            val prefix = bits.substring(3 + 7 * i, 10 + 7 * i)
            val odd = left.indexOf(prefix)
            digits[1 + i] = if (odd >= 0) odd else even.indexOf(prefix)
            group.append(if (odd >= 0) 'L' else 'G')
            digits[7 + i] = right.indexOf(bits.substring(50 + 7 * i, 57 + 7 * i))
        }
        digits[0] = parity.indexOf(group.toString())
        if (digits.any { it < 0 } || digits.indices.sumOf { digits[it] * (1 + 2 * (it % 2)) } % 10 != 0) return null
        return digits.joinToString("")
    }

    fun readRow(gray: IntArray): String? {
        if (gray.size < 190) return null
        val low = gray.min()
        val high = gray.max()
        if (high - low < 64) return null
        val mid = (low + high) / 2
        val transitions = gray.indices.drop(1).filter { (gray[it] < mid) != (gray[it - 1] < mid) }
        // 59 alternating runs between the two light margins. Sample each module at its centre.
        for (i in 0..transitions.size - 60) {
            val start = transitions[i]
            val end = transitions[i + 59]
            if (gray[start] >= mid || end - start < 190) continue
            val unit = (end - start) / 95.0
            val before = transitions.getOrNull(i - 1) ?: 0
            val after = transitions.getOrNull(i + 60) ?: gray.size
            if (start - before < 5 * unit || after - end < 5 * unit) continue
            val bits = buildString {
                for (n in 0 until 95) append(if (gray[start + ((n + .5) * unit).toInt()] < mid) '1' else '0')
            }
            val value = decode(bits) ?: decode(bits.reversed())
            if (value != null) return value
        }
        return null
    }
}
