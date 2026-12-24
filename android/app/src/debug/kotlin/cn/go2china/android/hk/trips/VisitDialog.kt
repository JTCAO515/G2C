package cn.go2china.android.hk.trips

import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import cn.go2china.android.R
import cn.go2china.android.shell.LocalAppNavigation
import kotlinx.coroutines.*
import java.io.IOException
import java.security.GeneralSecurityException

@Composable
internal fun VisitDialog(
    entry: VisitPage, vault: Roadbook, journey: Journey, zh: Boolean, close: () -> Unit,
) {
    val demo = LocalAppNavigation.current.isProbe
    val resources = LocalContext.current.resources
    val scope = rememberCoroutineScope()
    var page by remember(entry) { mutableStateOf(entry) }
    val card = page.selected
    val recap = page.recap
    val owner = entry.source.owner
    var print by remember(entry, zh) { mutableStateOf<VisitPrint?>(null) }
    var working by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }

    fun render(save: Boolean) {
        if (working || !owner.client.isCurrent()) return
        val preview = print
        val current = page
        working = true
        failed = false
        scope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    owner.active()
                    if (save) {
                        val visible = requireNotNull(preview)
                        vault.savePrint(journey, current, zh, demo, visible.png())
                        VisitPrint(visible.image, true)
                    } else {
                        val bytes = vault.savedPrint(journey, current, zh, demo)
                        if (bytes == null) renderVisit(resources, recap, card, zh, demo) else VisitPrint.open(bytes)
                    }
                }
                if (owner.client.isCurrent() && journey.guide === entry.source) print = result
            } catch (error: CancellationException) {
                throw error
            } catch (error: IOException) {
                failed = true
            } catch (error: GeneralSecurityException) {
                failed = true
            } catch (error: java.security.ProviderException) {
                failed = true
            } catch (error: IllegalArgumentException) {
                failed = true
            } finally {
                working = false
            }
        }
    }

    fun back() {
        failed = false
        when {
            print != null -> print = null
            page !== entry -> page = entry
            else -> close()
        }
    }
    Dialog(onDismissRequest = { if (!working) back() }, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize()) {
            Column(Modifier.safeDrawingPadding().padding(horizontal = 18.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.weight(1f)) {
                        SectionTitle(when {
                            print != null -> if (zh) "本机图片预览" else "Image preview"
                            card != null -> if (zh) "到访印章" else "Visit stamp"
                            else -> if (zh) "旅行回顾" else "Trip recap"
                        })
                    }
                    TextButton(::back, enabled = !working) {
                        Text(if (print == null && page === entry) (if (zh) "完成" else "Done") else if (zh) "返回" else "Back")
                    }
                }
                if (demo) Text(if (zh) "无网演示 · 非真实到访" else "Offline demo · Simulated visits",
                    color = MaterialTheme.colorScheme.error)
                if (working) LinearProgressIndicator(Modifier.fillMaxWidth())
                if (failed) Text(if (zh) "无法生成或核对本机图片，请重试。" else "Could not create or verify the image. Try again.",
                    color = MaterialTheme.colorScheme.error)
                val shown = print
                key(page, shown != null) {
                    Column(Modifier.weight(1f).verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(14.dp)) {
                        Spacer(Modifier.height(2.dp))
                        when {
                            shown != null -> Image(shown.image.asImageBitmap(),
                                if (zh) "本机图片预览" else "Image preview",
                                Modifier.fillMaxWidth().aspectRatio(shown.image.width.toFloat() / shown.image.height),
                                contentScale = ContentScale.Fit)
                            card != null -> VisitStamp(card, zh)
                            else -> RecapPanels(recap, zh) { stamp ->
                                if (!working) page = VisitPage(entry.source, recap, stamp)
                            }
                        }
                        Spacer(Modifier.height(2.dp))
                    }
                }
                if (shown?.stored == true) {
                    Hint(if (zh) "图片已加密保存在本机。再次打开此预览即可查看。" else
                        "Saved privately on this device. Open this preview again to view it.")
                } else {
                    val label = when {
                        shown == null -> if (zh) "本机预览" else "Preview on device"
                        card != null -> if (zh) "保存到访卡" else "Save visit card"
                        else -> if (zh) "保存长图" else "Save long image"
                    }
                    if (shown != null) Hint(if (zh) "只存本机，不写入相册或分享。" else "Private to this app. Nothing is shared.")
                    PlumButton(label, !working) { render(shown != null) }
                }
                Spacer(Modifier.height(12.dp))
            }
        }
    }
}

@Composable
private fun VisitStamp(card: PrintedStamp, zh: Boolean) {
    Paper {
        Text(card.serial(zh), color = MaterialTheme.colorScheme.error, fontWeight = FontWeight.SemiBold)
        Text(card.headline, fontSize = 32.sp, lineHeight = 40.sp, fontWeight = FontWeight.Bold)
        Hint(card.subtitle)
        Image(painterResource(R.drawable.tf105_lio_head), null, Modifier.size(136.dp).align(Alignment.CenterHorizontally))
        Text("到此", fontSize = 24.sp, color = MaterialTheme.colorScheme.error, fontWeight = FontWeight.Bold)
        SectionTitle(card.date.toString().replace("-", " · "))
        Hint(if (zh) "和 Lio 一起集章" else "Collected with Lio")
    }
}

@Composable
private fun RecapPanels(recap: TripRecap, zh: Boolean, openCard: (PrintedStamp) -> Unit) {
    Paper {
        SectionTitle(if (zh) "这趟中国之行" else "Your China trip")
        Text("${recap.start} – ${recap.end}", fontWeight = FontWeight.Medium)
        Image(painterResource(R.drawable.tf105_lio_head), null, Modifier.size(86.dp).align(Alignment.End))
    }
    Paper {
        SectionTitle(if (zh) "这趟旅行的数字" else "The trip in numbers")
        Text(recap.days(zh))
        Hint(recap.planLine(zh))
        Text(recap.marksLine(zh), color = MaterialTheme.colorScheme.primary)
    }
    if (recap.stamps.isNotEmpty()) Paper {
        SectionTitle(if (zh) "你标记到过的地方" else "Places you marked as visited")
        for (stamp in recap.stamps) {
            HorizontalDivider()
            Text(stamp.headline, fontWeight = FontWeight.SemiBold)
            Hint(stamp.subtitle)
            Text("${stamp.serial(zh)} · ${stamp.date}", color = MaterialTheme.colorScheme.error)
            TextButton({ openCard(stamp) }) { Text(if (zh) "查看到访卡" else "View stamp") }
        }
    }
    Paper {
        SectionTitle(if (zh) "Lio 想说" else "A word from Lio")
        Text(if (zh) "谢谢你带我一起走过这一程。" else "Thanks for sharing this trip with me.")
    }
}
