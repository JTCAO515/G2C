package cn.go2china.android.hk.trips

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cn.go2china.android.hk.lio.BrightFaceFullscreenDialog
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.shell.LocalAppNavigation
import java.time.ZoneId
import java.time.format.DateTimeFormatter

internal class DriverPlace(val name: String, val address: String?, val checked: Boolean)

@Composable
internal fun DriverDialog(place: DriverPlace, zh: Boolean, language: String = if (zh) "zh" else "en", dismiss: () -> Unit) {
    val locale = G2CLocale.normalize(language)
    val sanitized = remember(place) {
        PublicShowCardSanitizer.makePublicShowCard(
            id = "driver-${place.name.hashCode()}",
            requestZh = PublicShowCardSanitizer.DEFAULT_DRIVER_REQUEST_ZH,
            placeNameZh = place.name,
            addressZh = place.address,
        )
    }
    val brightFace = remember(place) {
        BrightFaceShowCard.forDriver(destinationZh = place.name, addressZh = place.address)
    }
    var showBrightFace by remember(place) { mutableStateOf(false) }
    if (showBrightFace && brightFace != null) {
        BrightFaceFullscreenDialog(card = brightFace, language = language) { showBrightFace = false }
        return
    }
    AlertDialog(
        onDismissRequest = dismiss,
        title = { Text(sanitized?.requestZh ?: PublicShowCardSanitizer.DEFAULT_DRIVER_REQUEST_ZH) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                if (LocalAppNavigation.current.isProbe) Text("离线演示 · Offline demo", color = MaterialTheme.colorScheme.error)
                if (sanitized == null) {
                    Text(G2CCopy.showCardUnavailable(locale), color = MaterialTheme.colorScheme.error)
                } else {
                    Text(sanitized.placeNameZh, fontSize = 30.sp, lineHeight = 38.sp, fontWeight = FontWeight.Bold)
                    sanitized.addressZh?.let { Text(it, fontSize = 21.sp, lineHeight = 29.sp) }
                    if (!place.checked) Text("地点尚未核实，请先帮我确认。", color = MaterialTheme.colorScheme.error)
                    if (!zh) Hint(if (place.checked) "Please take me here." else "Please confirm the destination first.")
                    Hint(G2CCopy.showCardCleanHint(locale))
                    if (brightFace != null) {
                        Button(
                            onClick = { showBrightFace = true },
                            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                        ) {
                            Text(G2CCopy.brightFaceFullscreenButton(locale))
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(dismiss) { Text(if (zh) "完成" else "Done") } },
    )
}

internal class HotelTarget(val trip: TripGuide, val city: GuideCity, val saved: HotelCard?)

@Composable
internal fun HotelDialog(
    target: HotelTarget,
    zh: Boolean,
    dismiss: () -> Unit,
    save: (HotelCard) -> Unit,
    forget: () -> Unit,
    language: String = if (zh) "zh" else "en",
) {
    val locale = G2CLocale.normalize(language)
    val saved = target.saved
    val booked = target.city.stay?.takeIf { it.booked }
    var name by remember(target) { mutableStateOf(saved?.name ?: booked?.name?.takeIf { it.containsHan() }.orEmpty()) }
    var address by remember(target) { mutableStateOf(saved?.address ?: booked?.address?.takeIf { it.containsHan() }.orEmpty()) }
    var editing by remember(target) { mutableStateOf(saved == null) }
    var removing by remember(target) { mutableStateOf(false) }
    var showBrightFace by remember(target) { mutableStateOf(false) }
    if (removing) {
        AlertDialog(onDismissRequest = { removing = false },
            title = { Text(if (zh) "移除此设备上的酒店卡？" else "Remove the hotel card from this device?") },
            text = { Text(if (zh) "不会修改出行或取消预订。" else "Your journey and bookings will stay unchanged.") },
            confirmButton = { TextButton(forget) { Text(if (zh) "移除" else "Remove") } },
            dismissButton = { TextButton({ removing = false }) { Text(if (zh) "取消" else "Cancel") } })
    } else if (!editing && saved != null) {
        val sanitized = remember(saved) {
            PublicShowCardSanitizer.makePublicShowCard(
                id = "hotel-${saved.name.hashCode()}",
                requestZh = PublicShowCardSanitizer.DEFAULT_HOTEL_REQUEST_ZH,
                placeNameZh = saved.name,
                addressZh = saved.address,
            )
        }
        val brightFace = remember(saved) {
            BrightFaceShowCard.forHotel(hotelNameZh = saved.name, addressZh = saved.address)
        }
        if (showBrightFace && brightFace != null) {
            BrightFaceFullscreenDialog(card = brightFace, language = language) { showBrightFace = false }
            return
        }
        AlertDialog(
            onDismissRequest = dismiss,
            title = { Text(sanitized?.requestZh ?: PublicShowCardSanitizer.DEFAULT_HOTEL_REQUEST_ZH) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (LocalAppNavigation.current.isProbe) Text("离线演示 · Offline demo", color = MaterialTheme.colorScheme.error)
                    if (sanitized == null) {
                        Text(G2CCopy.showCardUnavailable(locale), color = MaterialTheme.colorScheme.error)
                    } else {
                        Text(sanitized.placeNameZh, fontSize = 29.sp, lineHeight = 36.sp, fontWeight = FontWeight.Bold)
                        sanitized.addressZh?.let { Text(it, fontSize = 21.sp, lineHeight = 30.sp) }
                        Hint(if (zh) "本人确认的司机卡，不含预订状态" else "My driver card · No booking status")
                        Hint(G2CCopy.showCardCleanHint(locale))
                        if (brightFace != null) {
                            Button(
                                onClick = { showBrightFace = true },
                                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                            ) {
                                Text(G2CCopy.brightFaceFullscreenButton(locale))
                            }
                        }
                    }
                    Row {
                        TextButton({ editing = true }) { Text(if (zh) "编辑" else "Edit") }
                        TextButton({ removing = true }) { Text(if (zh) "移除" else "Remove") }
                    }
                }
            },
            confirmButton = { TextButton(dismiss) { Text(if (zh) "完成" else "Done") } },
        )
    } else {
        val trimmedName = name.trim()
        val trimmedAddress = address.trim()
        val hasPrivateLeak = PublicShowCardSanitizer.containsPrivateLeak(trimmedName) ||
            PublicShowCardSanitizer.containsPrivateLeak(trimmedAddress)
        val previewCard = if (hasPrivateLeak) null else PublicShowCardSanitizer.makePublicShowCard(
            id = "hotel-preview",
            requestZh = PublicShowCardSanitizer.DEFAULT_HOTEL_REQUEST_ZH,
            placeNameZh = trimmedName,
            addressZh = trimmedAddress,
        )
        AlertDialog(onDismissRequest = dismiss, title = { Text(if (zh) "确认我的酒店" else "Confirm my hotel") },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Hint(if (zh) "请对照订单确认分店和中文地址。只存本机，不会下单。" else
                        "Check the branch and Chinese address against your reservation. Saved locally only.")
                    OutlinedTextField(name, { name = it }, singleLine = true,
                        isError = PublicShowCardSanitizer.containsPrivateLeak(trimmedName),
                        label = { Text(if (zh) "酒店中文名" else "Hotel name in Chinese") })
                    OutlinedTextField(address, { address = it }, singleLine = true,
                        isError = PublicShowCardSanitizer.containsPrivateLeak(trimmedAddress),
                        label = { Text(if (zh) "中文地址" else "Address in Chinese") })
                    if (hasPrivateLeak) {
                        Text(
                            cn.go2china.android.i18n.G2CCopy.hotelPrivateLeakWarning(locale),
                            color = MaterialTheme.colorScheme.error,
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                }
            }, confirmButton = {
                val valid = !hasPrivateLeak &&
                    previewCard != null &&
                    trimmedName.let { it.length in 1..120 && it.containsHan() && it.none(Char::isISOControl) } &&
                    trimmedAddress.let { it.length in 1..300 && it.containsHan() && it.none(Char::isISOControl) }
                TextButton({ save(HotelCard(trimmedName, trimmedAddress)) }, enabled = valid) {
                    Text(if (zh) "保存并出示" else "Save and show")
                }
            }, dismissButton = { TextButton(dismiss) { Text(if (zh) "取消" else "Cancel") } })
    }
}

@Composable
internal fun BookPage(
    copy: OfflineCopy?, latest: TripGuide?, zh: Boolean, busy: Boolean, readFailed: Boolean,
    keep: () -> Unit, remove: (OfflineCopy) -> Unit, retry: () -> Unit,
    hotel: (TripGuide, GuideCity) -> Unit, select: (GuideStop) -> Unit,
) {
    if (readFailed) {
        Hint(if (zh) "无法读取本机副本，未更改已存路书。" else "Couldn’t open the local copy. Your saved roadbook is unchanged.")
        PlumButton(if (zh) "重新打开" else "Try again", !busy, retry)
        return
    }
    if (latest != null && copy?.matches(latest) != true) {
        Paper {
            SectionTitle(latest.title)
            Hint(if (zh) "保存当前第 ${latest.revision.version} 版，离线时可查看日程和地址。" else
                "Keep v${latest.revision.version} on this device for offline access to stops and addresses.")
            PlumButton(if (zh) "保存离线路书" else "Save offline roadbook", !busy, keep)
        }
    }
    if (copy == null) {
        if (!busy) Hint(if (zh) "本机还没有路书。请先读取当前出行，再保存离线副本。" else
            "No saved copy yet. Load your current journey first to save a roadbook.")
        return
    }
    val guide = copy.guide
    val whenSaved = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm").withZone(ZoneId.systemDefault()).format(copy.saved)
    SectionTitle(guide.title)
    Hint(if (zh) "本机只读副本 · 第 ${guide.revision.version} 版 · $whenSaved" else
        "Read-only copy · v${guide.revision.version} · $whenSaved")
    if (latest != null && latest.revision != guide.revision) {
        Text(if (zh) "此副本和当前行程不同。" else "This copy differs from your current trip.",
            color = MaterialTheme.colorScheme.error)
    } else if (latest != null && !copy.matches(latest)) {
        Hint(if (zh) "如需更新住宿信息，请重新保存路书。" else "Save again to refresh the stay details.")
    }
    ItineraryCanvas(guide, zh, null, java.time.LocalDate.now(), true, { hotel(guide, it) },
        { _, stop -> select(stop) }, bookedAtSave = copy.booked)
    TextButton({ remove(copy) }, enabled = !busy) {
        Text(if (zh) "移除此离线副本" else "Remove offline copy", color = MaterialTheme.colorScheme.error)
    }
}
