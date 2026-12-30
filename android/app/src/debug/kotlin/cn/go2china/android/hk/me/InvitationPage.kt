package cn.go2china.android.hk.me

import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.Intent
import android.graphics.Bitmap
import android.util.LruCache
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import java.io.File
import java.io.IOException
import java.io.ByteArrayOutputStream
import kotlinx.coroutines.*

private class Print(val key: PostcardKey,val image: Bitmap) {
    fun png(): ByteArray = ByteArrayOutputStream().use { out ->
        if (!image.compress(Bitmap.CompressFormat.PNG,100,out)) throw IOException("PNG unavailable")
        out.toByteArray()
    }
}

@Composable
internal fun InvitationPage(api: MeApi,language: String,nickname: InvitationNickname?,
                            pickerActive: (Boolean) -> Unit) {
    val context = LocalContext.current
    val work = rememberCoroutineScope()
    fun t(en: String,zh: String) = if (language == "zh") zh else en
    val draft = remember(api,language) { InvitationDraft(language,api) }
    val initial = remember { draft.selected }
    var key by remember { mutableStateOf(initial) }
    var print by remember { mutableStateOf<Print?>(null) }
    val cache = remember { LruCache<PostcardKey,Print>(4) }
    var signing by remember { mutableStateOf(false) }
    var signature by remember { mutableStateOf("") }
    var confirming by remember { mutableStateOf(false) }
    var sharedFile by remember { mutableStateOf<File?>(null) }
    var failure by remember { mutableStateOf(false) }
    var retry by remember { mutableIntStateOf(0) }
    var notice by remember { mutableStateOf("") }
    var exporting by remember { mutableStateOf<Print?>(null) }
    val current = print?.takeIf { draft.canUse(it.key,api.current()) }
    val failed = t("Couldn’t export this postcard. Try again.","导出失败，请重试。")
    fun preview(next: PostcardKey) {
        if (key == next) return
        key = next
        failure = false
        notice = ""
        if (print?.key?.signature != next.signature || next.signature != null) print = null
        cache.get(next)?.let { print = it }
    }
    fun clearNickname() {
        confirming = false
        if (draft.usingNickname()) {
            signing = false
            signature = ""
            preview(draft.select(key.city))
        }
    }
    fun discardShare() {
        val file = sharedFile ?: return
        if (file.exists() && !file.delete()) notice = t("Couldn’t remove the temporary image.","未能移除临时图片。")
        sharedFile = null
    }
    DisposableEffect(draft) {
        onDispose {
            draft.select(draft.selected.city)
            discardShare()
        }
    }
    val chooser = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        pickerActive(false)
        discardShare()
        exporting = null
    }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("image/png")) { uri ->
        pickerActive(false)
        val original = exporting
        if (uri == null || original == null || !draft.canUse(original.key,api.current())) {
            clearNickname()
            exporting = null
        } else work.launch {
            var outcome = failed
            try {
                withContext(Dispatchers.IO) {
                    val png = original.png()
                    ensureActive()
                    if (!draft.canUse(original.key,api.current())) throw IOException()
                    val out = context.contentResolver.openOutputStream(uri,"wt") ?: throw IOException()
                    out.use {
                        ensureActive()
                        if (!draft.canUse(original.key,api.current())) throw IOException()
                        it.write(png)
                    }
                }
                outcome = t("Saved","已保存")
            } catch (_: IOException) {
                outcome = failed
            } catch (_: SecurityException) {
                outcome = failed
            } finally {
                clearNickname()
                if (api.current()) notice = outcome
                exporting = null
            }
        }
    }
    fun share(original: Print) {
        if (!draft.canUse(original.key,api.current()) || exporting != null ||
            (signing && original.key.signature == null)) return
        exporting = original
        work.launch {
            var launched = false
            var temp: File? = null
            try {
                val file = withContext(Dispatchers.IO) {
                    val png = original.png()
                    ensureActive()
                    if (!draft.canUse(original.key,api.current())) throw IOException()
                    val dir = File(context.cacheDir,"tf105-postcards")
                    if (!dir.exists() && !dir.mkdirs()) throw IOException()
                    val ownerPrefix = OfflineArtifactCleaner.ownerDigest(api.client.scope)
                    val target = File.createTempFile("invitation-$ownerPrefix-",".png",dir)
                    temp = target
                    target.writeBytes(png)
                    target
                }
                if (!draft.canUse(original.key,api.current())) throw IOException()
                val uri = FileProvider.getUriForFile(context,context.packageName+".share",file)
                val send = Intent(Intent.ACTION_SEND).apply {
                    type = "image/png"
                    putExtra(Intent.EXTRA_STREAM,uri)
                    clipData = ClipData.newUri(context.contentResolver,"Go2China",uri)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
                if (!draft.canUse(original.key,api.current())) throw IOException()
                sharedFile = file
                pickerActive(true)
                chooser.launch(Intent.createChooser(send,t("Share your invitation","分享邀请")))
                launched = true
            } catch (_: IOException) {
                notice = failed
            } catch (_: ActivityNotFoundException) {
                notice = failed
            } catch (_: IllegalArgumentException) {
                notice = failed
            } catch (_: SecurityException) {
                notice = failed
            } finally {
                clearNickname()
                if (!launched) {
                    sharedFile = temp
                    discardShare()
                    pickerActive(false)
                    exporting = null
                    notice = failed
                }
            }
        }
    }

    LaunchedEffect(key,retry) {
        if (!draft.canUse(key,api.current())) return@LaunchedEffect
        val wanted = key
        if (print?.key == wanted) return@LaunchedEffect
        if (print != null || wanted != initial) delay(60)
        try {
            val next = withContext(Dispatchers.Default) { Print(wanted,renderPostcard(context.resources,wanted)) }
            ensureActive()
            if (draft.canUse(wanted,api.current())) {
                print = next
                if (wanted.signature == null) cache.put(wanted,next)
            }
        } catch (_: IOException) {
            if (key == wanted) failure = true
        }
    }

    Text(t("Choose a city","选择城市"), style = MaterialTheme.typography.titleLarge)
    LazyRow(horizontalArrangement = Arrangement.spacedBy(10.dp),contentPadding = PaddingValues(3.dp)) {
        items(stamps,key = { it.id }) { city ->
            val active = city.id == key.city
            val tint = if (active) Color(0xff006e75) else MaterialTheme.colorScheme.onSurfaceVariant
            Column(Modifier.width(82.dp).semantics { selected = active }
                .clickable(enabled = exporting == null) { preview(draft.move(city.id)) },
                horizontalAlignment = Alignment.CenterHorizontally,verticalArrangement = Arrangement.spacedBy(7.dp)) {
                Box(Modifier.size(82.dp,90.dp).background(Color.White).border(if (active) 3.dp else 1.dp,tint).padding(5.dp)) {
                    Image(painterResource(city.art),null,Modifier.fillMaxSize(),contentScale = ContentScale.Crop)
                }
                Text(city.name(language),maxLines = 1,overflow = TextOverflow.Ellipsis,color = tint,
                    style = MaterialTheme.typography.labelMedium)
            }
        }
    }
    Box(Modifier.fillMaxWidth().aspectRatio(1200f/1040).clip(RoundedCornerShape(18.dp))
        .background(Color(0xfffff0d4)),contentAlignment = Alignment.Center) {
        val city = stamps.first { it.id == key.city }.name(language)
        print?.takeIf { it === current || (key.signature == null && it.key.signature == null && api.current()) }?.let {
            Image(it.image.asImageBitmap(),if (current != null) t("Greetings from $city","来自$city 的问候") else null,
                Modifier.fillMaxSize(),alpha = if (current == null) 0.5f else 1f)
        }
        if (failure) Button(onClick = { failure = false; retry++ }) { Text(t("Retry preview","重新生成预览")) }
        else if (current == null) CircularProgressIndicator()
    }
    // A loaded name is never a signature until this invitation's explicit confirmation.
    Row(verticalAlignment = Alignment.CenterVertically) {
        Switch(checked = signing, enabled = exporting == null,onCheckedChange = {
            signing = it
            signature = ""
            confirming = false
            preview(draft.select(key.city))
        })
        Text(t("Add a public signature","添加公开署名"),Modifier.padding(start = 12.dp))
    }
    if (signing) {
        val name = nickname?.current(api)
        if (draft.usingNickname()) {
            if (name != null) Text(t("Signed as $name","署名为$name"))
            TextButton(enabled = exporting == null,onClick = { preview(draft.select(key.city)) }) {
                Text(t("Remove nickname","移除昵称"))
            }
        } else {
            if (nickname != null && name != null) {
                OutlinedButton(enabled = exporting == null,onClick = { confirming = true }) {
                    Text(t("Use my nickname","使用我的昵称"))
                }
                if (confirming) AlertDialog(
                    onDismissRequest = { confirming = false },
                    title = { Text(t("Sign as $name?","署名为「$name」？")) },
                    text = { Text(t("This nickname will be visible to anyone who sees this postcard.",
                        "任何看到这张明信片的人都能看到这个昵称。")) },
                    dismissButton = { TextButton(onClick = { confirming = false }) { Text(t("Cancel","取消")) } },
                    confirmButton = { TextButton(onClick = {
                        confirming = false
                        signature = ""
                        try {
                            preview(draft.signAs(nickname))
                        } catch (e: MeFailure) {
                            preview(draft.select(key.city))
                            notice = e.issue.message(language)
                        }
                    }) { Text(t("Use on this postcard","仅用于这张明信片")) } })
            } else {
                Text(t("No eligible nickname loaded. Open your profile to check your name, or type a signature below.",
                    "暂无可用昵称。可先点「我的」页的铅笔核对昵称，或在下方手填署名。"),
                    style = MaterialTheme.typography.bodySmall)
            }
            OutlinedTextField(signature,onValueChange = {
                if (it.matches(Regex("[\\p{L}\\p{M} ’'-]{0,24}"))) {
                    signature = it
                    preview(draft.select(key.city,it.trim().takeIf { s -> s.any(Char::isLetter) }))
                }
            },enabled = exporting == null,modifier = Modifier.fillMaxWidth(),singleLine = true,
                label = { Text(t("Signature · letters only","署名 · 仅限文字")) })
        }
    }
    val ready = current != null && exporting == null && (!signing || key.signature != null)
    Button(onClick = { current?.let(::share) },enabled = ready,modifier = Modifier.fillMaxWidth().heightIn(min = 54.dp)) {
        Text(t("Share Your Invitation","分享邀请"))
    }
    OutlinedButton(enabled = ready,modifier = Modifier.fillMaxWidth(),onClick = {
        if (current != null && draft.canUse(current.key,api.current()) && exporting == null &&
            (!signing || current.key.signature != null)) {
            exporting = current
            try {
                pickerActive(true)
                picker.launch("Go2China-${key.city}.png")
            } catch (_: SecurityException) {
                pickerActive(false)
                clearNickname()
                exporting = null
                notice = failed
            } catch (_: ActivityNotFoundException) {
                pickerActive(false)
                clearNickname()
                exporting = null
                notice = failed
            }
        }
    }) { Text(t("Save image","保存图片")) }
    if (notice.isNotEmpty()) Text(notice)
    Text(t("The code only marks this invitation. Friends register or sign in themselves. It doesn’t grant beta access.",
        "来源码只标记这张邀请。朋友需自行注册或登录，不获得内测资格。"),
        style = MaterialTheme.typography.bodyMedium,color = MaterialTheme.colorScheme.onSurfaceVariant)
}
