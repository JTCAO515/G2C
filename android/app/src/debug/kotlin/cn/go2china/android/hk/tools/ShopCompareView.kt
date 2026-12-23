package cn.go2china.android.hk.tools

import android.graphics.Bitmap
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import java.time.LocalDate
import kotlinx.coroutines.*

private suspend fun barcode(bitmap: Bitmap) = withContext(Dispatchers.Default) {
    val row = IntArray(bitmap.width)
    val hits = mutableMapOf<String, Int>()
    for (step in 1..39) {
        ensureActive()
        bitmap.getPixels(row, 0, row.size, 0, step * bitmap.height / 40, row.size, 1)
        for (i in row.indices) {
            val pixel = row[i]
            row[i] = ((pixel shr 16 and 255) + 2 * (pixel shr 8 and 255) + (pixel and 255)) / 4
        }
        val code = ShopBarcode.readRow(row) ?: continue
        hits[code] = hits.getOrDefault(code, 0) + 1
    }
    hits.filterValues { it >= 2 }.keys.singleOrNull() ?: ""
}

private class ShopEditor {
    var draft by mutableStateOf(ShopComparison<Media>())
    var comparing by mutableStateOf(false)
    var card by mutableStateOf(false)
    var code by mutableStateOf<String?>(null)

    fun original(media: Media?) {
        draft = draft.replaceOriginal(media)
        code = null
        comparing = false
        card = false
    }
}

@Composable
internal fun Toolkit.ShopNote() {
    if (!client.isCurrent()) return
    val editor = remember(client, language, nav.canSendToLio) { ShopEditor() }
    val draft = editor.draft
    val samples = if (nav.isProbe) LocalToolSamples.current else null
    val scope = rememberCoroutineScope()
    val focus = LocalFocusManager.current
    val scroll = path.last().scroll
    fun panel(compare: Boolean) {
        if (compare == editor.comparing) return
        focus.clearFocus()
        editor.comparing = compare
        scope.launch { scroll.scrollTo(0) }
    }

    val primary = draft.original
    LaunchedEffect(editor, primary) {
        primary?.preview?.let {
            val result = barcode(it)
            if (client.isCurrent() && nav.canSendToLio && editor.draft.original === primary) editor.code = result
        }
    }
    BackHandler(enabled = editor.comparing && !editor.card) { panel(false) }
    Note(t("图片和记录只在本页使用。换原图或离开购物页后清空，不上传图片或查询实时价格。",
        "Photos and notes stay here. Replacing the original or leaving Shop clears them. No uploads or live prices."))
    if (primary != null) {
        Tabs(listOf(t("规格", "Specs"), t("对照", "Compare")), if (editor.comparing) 1 else 0) { panel(it == 1) }
    }
    if (primary != null && editor.comparing) {
        key(primary) { ComparePhotos(editor, primary, samples) }
        ShopOutcomeCard(draft)
        InquiryButton(editor)
        ShopPrices(editor, includeReference = true)
        Section(t("逐项核对", "Check each specification"))
        Note(t("请根据两张图手动选择。看不清时保留「未确认」。",
            "Compare the photos yourself. Leave anything unclear unconfirmed."))
        ShopFields(editor, comparing = true)
        if (draft.paired) {
            ShopTerms(editor)
            ShopOutcomeCard(draft)
            InquiryButton(editor)
        }
        OutlinedButton({ panel(false) }, Modifier.fillMaxWidth()) {
            Text(t("返回规格或更换原图", "Back to specs or replace original"))
        }
    } else {
        Section(t("店内商品", "In-store item"))
        if (nav.canSendToLio) {
            MediaPicker(true, true, primary, example = samples?.let { it::shopLabel }) {
                if (client.isCurrent() && nav.canSendToLio) editor.original(it)
            }
        } else AiNotice()
        if (primary != null) {
            when (val result = editor.code) {
                null -> LinearProgressIndicator(Modifier.fillMaxWidth())
                "" -> Note(t("未读到清晰的 EAN-13 条码，可手填规格。", "No clear EAN-13 barcode. Enter the specs below."))
                else -> Text(t("本机识别，请核对条码 ", "Verify barcode · ") + result)
            }
            Button({ panel(true) }, Modifier.fillMaxWidth()) {
                Text(if (draft.paired) t("继续对照", "Continue comparison")
                    else t("添加参考图，开始对照", "Compare with a reference photo"))
            }
        }
        ShopPrices(editor, includeReference = false)
        val amount = shopCny(draft.quote)
        Surface(shape = RoundedCornerShape(20.dp), color = MaterialTheme.colorScheme.primaryContainer) {
            Column(Modifier.fillMaxWidth().padding(16.dp)) {
                Text(if (amount == null) "请问这个多少钱？" else "请问这件是 ¥${amount.toPlainString()} 吗？",
                    style = MaterialTheme.typography.headlineSmall)
                Note(if (amount == null) "How much is this?" else "Is this ¥${amount.toPlainString()}?")
            }
        }
        Choice(t("商品类别", "Category"), draft.category.name, ShopCategory.entries.map { it.name },
            title = { ShopCategory.valueOf(it).let { c -> t(c.cn, c.en) } }) {
            val next = ShopCategory.valueOf(it)
            if (next != draft.category) editor.draft = editor.draft.copy(category = next, matches = emptyMap())
        }
        Guidance(draft.category)
        ShopFields(editor, comparing = false)
        LocalField(t("商品备注", "Item notes"), draft.note, 280) {
            editor.draft = editor.draft.copy(note = it)
        }
        InquiryButton(editor)
        Entry(t("面对面问价", "Ask face to face")) { open(Page.Face) }
        Entry(t("汇率换算", "Currency Converter"), t("仅带入有效报价，金额在本机换算。", "Only a valid quote carries over. Converted locally.")) {
            val input = amount?.takeIf { it.precision() - it.scale() <= 12 }?.toPlainString().orEmpty()
            request(Tool.Currency, Field.From to "CNY", Field.To to "USD", Field.Amount to input)
        }
    }
    if (editor.card) InquiryCard(editor)
}

@Composable
private fun Toolkit.ComparePhotos(editor: ShopEditor, primary: Media, samples: ToolSamples?) {
    val reference = editor.draft.reference
    var replacing by remember { mutableStateOf(false) }
    var enlarged by remember(reference) { mutableStateOf<Bitmap?>(null) }
    Section(t("两图对照", "Side by side"))
    Note(t("轻点放大。请遮住订单号、姓名和地址。参考图只在本机查看。",
        "Tap to enlarge. Hide names, addresses and order numbers. Reference photos stay on this device."))
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for ((label, media) in listOf(t("店内原图", "In store") to primary, t("参考图", "Reference") to reference)) {
            val bitmap = media?.preview
            Surface(onClick = { enlarged = bitmap }, enabled = bitmap != null,
                modifier = Modifier.weight(1f), shape = RoundedCornerShape(16.dp),
                color = MaterialTheme.colorScheme.surfaceContainerLow) {
                Column(Modifier.padding(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Box(Modifier.fillMaxWidth().height(108.dp), contentAlignment = Alignment.Center) {
                        if (bitmap != null) Image(bitmap.asImageBitmap(), label, Modifier.fillMaxSize(), contentScale = ContentScale.Fit)
                        else Text(t("待添加", "Add below"), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Text(label, style = MaterialTheme.typography.labelLarge)
                }
            }
        }
    }
    if (reference == null || replacing) {
        MediaPicker(true, true, null, example = samples?.let { it::shopReference }) { next ->
            if (client.isCurrent() && nav.canSendToLio && editor.draft.original === primary) {
                editor.draft = editor.draft.replaceReference(primary, next)
                if (next != null) replacing = false
            }
        }
    } else {
        Note(t("更换或移除参考图会清空参考价、核对标记和购买条件。",
            "Replacing or removing the reference clears its price, checks and terms."))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            OutlinedButton({ replacing = true }, Modifier.weight(1f)) { Text(t("更换参考图", "Replace reference")) }
            TextButton({ editor.draft = editor.draft.replaceReference(primary, null) }, Modifier.weight(1f)) {
                Text(t("移除参考图", "Remove reference"))
            }
        }
    }
    enlarged?.let { bitmap ->
        AlertDialog(onDismissRequest = { enlarged = null }, text = {
            Image(bitmap.asImageBitmap(), t("商品图", "Item photo"), Modifier.fillMaxWidth().heightIn(max = 460.dp))
        }, confirmButton = { TextButton({ enlarged = null }) { Text(t("关闭", "Close")) } })
    }
}

@Composable
private fun LocalField(label: String, value: String, limit: Int, change: (String) -> Unit) {
    OutlinedTextField(value, { change(shopText(it, limit)) }, Modifier.fillMaxWidth(),
        label = { Text(label) }, shape = RoundedCornerShape(16.dp), singleLine = true)
}

@Composable
private fun Toolkit.Quote(label: String, value: String, change: (String) -> Unit) {
    val invalid = value.isNotBlank() && shopCny(value) == null
    OutlinedTextField(value, { change(it.take(33)) }, Modifier.fillMaxWidth(), label = { Text(label) },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), singleLine = true,
        shape = RoundedCornerShape(16.dp), isError = invalid)
    if (invalid) Text(t("请输入一个大于 0 的人民币金额，最多两位小数。",
        "Enter one positive CNY amount with up to two decimal places."), color = MaterialTheme.colorScheme.error)
}

@Composable
private fun Toolkit.ShopPrices(editor: ShopEditor, includeReference: Boolean) {
    val draft = editor.draft
    Quote(t("商家报价（人民币）", "Store quote (CNY)"), draft.quote) {
        editor.draft = editor.draft.copy(quote = it)
    }
    if (includeReference && draft.paired) {
        Quote(t("参考报价（人民币）", "Reference price (CNY)"), draft.referenceQuote) {
            editor.draft = editor.draft.copy(referenceQuote = it)
        }
        draft.difference?.let { delta ->
            val diff = delta.abs().toPlainString()
            Text(when (delta.signum()) {
                1 -> t("店内报价高 ¥$diff", "Store quote is ¥$diff higher")
                -1 -> t("店内报价低 ¥$diff", "Store quote is ¥$diff lower")
                else -> t("两笔报价相同", "Both quotes are equal")
            }, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Note(t("仅比较手填报价。请另行核对版本、保修、税费和离境前的到货安排。",
                "Only the entered prices are compared. Check edition, warranty, tax and delivery before departure."))
        }
        LocalField(t("参考来源备注", "Reference source"), draft.source, 120) {
            editor.draft = editor.draft.copy(source = it)
        }
    }
}

@Composable
private fun Toolkit.ShopFields(editor: ShopEditor, comparing: Boolean) {
    val draft = editor.draft
    for (spec in ShopSpec.entries) key(spec) {
        val label = t(spec.cn, spec.en)
        val value = draft.specs[spec].orEmpty()
        LocalField(label, value, 64) { editor.draft = editor.draft.edit(spec, it) }
        if (comparing) {
            val current = draft.matches[spec] ?: ShopMatch.Unknown
            val options = listOf(t("未确认", "Unsure"), t("一致", "Match"), t("不符", "Different"))
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                ShopMatch.entries.forEach { option ->
                    FilterChip(selected = option == current,
                        onClick = { editor.draft = editor.draft.mark(spec, option) },
                        label = { Text(options[option.ordinal]) },
                        enabled = draft.paired && (option != ShopMatch.Match || value.isNotBlank()),
                        modifier = Modifier.heightIn(min = 48.dp))
                }
            }
        }
    }
}

@Composable
private fun Toolkit.ShopOutcomeCard(draft: ShopComparison<Media>) {
    val title = when (draft.outcome) {
        ShopOutcome.Incomplete -> t("信息不足，不标为同款", "More details needed")
        ShopOutcome.Different -> t("规格有差异，仅作相似款参考", "Specs differ · Similar item only")
        ShopOutcome.Candidate -> t("同规格参考项，请再核对条款", "Same specs indicated · Check the terms")
    }
    fun names(fields: List<ShopSpec>) = fields.joinToString(t("、", ", ")) { t(it.cn, it.en) }
    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(18.dp), color = MaterialTheme.colorScheme.primaryContainer) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            if (!draft.paired) Text(t("请先添加参考图，再逐项核对。", "Add a reference photo before comparing."))
            if (draft.differing.isNotEmpty()) Text(t("不符项 · ", "Different · ") + names(draft.differing))
            if (draft.missing.isNotEmpty()) Text(t("待核对 · ", "Unconfirmed · ") + names(draft.missing))
            Note(t("依据你的手动核对。照片和条码无法证明是同一商品，也不能判断真伪或价值。",
                "Based on your own checks. Photos and barcodes cannot establish identical products, authenticity or value."))
        }
    }
}

@Composable
private fun Toolkit.Guidance(category: ShopCategory) {
    when (category) {
        ShopCategory.General -> Unit
        ShopCategory.Electronics -> Note(t("请核对地区版本、插头、电压、容量、随附配件和保修地区。",
            "Check the regional edition, plug, voltage, capacity, accessories and warranty region."))
        ShopCategory.Crafts -> Note(t("核对材质、等级、产地标识，以及茶叶净重、生产日期和批次。图片不能鉴定真伪或估价。",
            "Check material, grade, origin, net weight, production date and batch. A photo cannot authenticate or appraise an item."))
        ShopCategory.Luxury -> Note(t("核对款式编码、尺寸、材质、配件、封签和退换限制。图片不能鉴定真伪或估价。",
            "Check model, size, materials, accessories, seals and exchange terms. A photo cannot authenticate or appraise an item."))
    }
}

@Composable
private fun Toolkit.ShopTerms(editor: ShopEditor) {
    val draft = editor.draft
    Section(t("购买条件与到货时间", "Terms and delivery"))
    Guidance(draft.category)
    for (term in ShopTerm.entries) key(term) {
        val answer = draft.terms[term] ?: ShopAnswer.Unknown
        Choice(t(term.cn, term.en), answer.name, ShopAnswer.entries.map { it.name },
            title = {
                when (ShopAnswer.valueOf(it)) {
                    ShopAnswer.Unknown -> t("未确认", "Not confirmed")
                    ShopAnswer.Yes -> t("是", "Yes")
                    ShopAnswer.No -> t("否", "No")
                }
            }) {
            editor.draft = editor.draft.copy(terms = editor.draft.terms + (term to ShopAnswer.valueOf(it)))
        }
    }
    LocalField(t("退换货条件", "Return and exchange policy"), draft.returns, 160) {
        editor.draft = editor.draft.copy(returns = it)
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(t("记录预计到货日", "Note estimated delivery"), Modifier.weight(1f))
        Switch(checked = draft.delivery != null, onCheckedChange = {
            editor.draft = editor.draft.copy(delivery = if (it) today() else null)
        })
    }
    draft.delivery?.let { day ->
        DateField(t("预计到货", "Delivery"), day.toString()) {
            editor.draft = editor.draft.copy(delivery = LocalDate.parse(it))
        }
        Note(if (day < today()) t("该到货日期已过，请向商家重新确认。", "This delivery date has passed. Check with the seller.")
            else t("没有可核实的离境日期，无法判断能否在离境前送达。",
                "No verified departure date. Check that delivery works for your departure."))
    }
}

@Composable
private fun Toolkit.InquiryButton(editor: ShopEditor) {
    Button(onClick = { if (client.isCurrent()) editor.card = true }, modifier = Modifier.fillMaxWidth().heightIn(min = 50.dp)) {
        Text(t("出示中文问询卡", "Show inquiry card in Chinese"))
    }
}

@Composable
private fun Toolkit.InquiryCard(editor: ShopEditor) {
    val draft = editor.draft
    var translate by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = { editor.card = false },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                if (nav.isProbe) Text("离线演示 · SAMPLE", color = MaterialTheme.colorScheme.error)
                Text(draft.inquiryLead(editor.code?.ifEmpty { null }), style = MaterialTheme.typography.titleMedium)
                Text("请问以下四项怎么算？", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                shopQuestions.forEachIndexed { i, question ->
                    Text("${i + 1}. ${question.first}", style = MaterialTheme.typography.titleLarge)
                    if (translate) Note(question.second)
                }
                Note("仅供现场沟通确认，不含真伪判断或估价信息。")
                TextButton({ translate = !translate }) {
                    Text(if (translate) t("隐藏英文", "Hide English") else t("查看英文", "Show English"))
                }
                if (!nav.canSendToLio) Note(t("面对面翻译需要先开启 AI 处理。", "Enable AI processing to use Face to Face."))
            }
        },
        confirmButton = { TextButton({ editor.card = false }) { Text(t("完成", "Done")) } },
        dismissButton = {
            TextButton(onClick = {
                if (client.isCurrent() && nav.canSendToLio) {
                    editor.card = false
                    open(Page.Face)
                }
            }, enabled = nav.canSendToLio) { Text(t("面对面翻译", "Face to Face")) }
        }
    )
}
