package cn.go2china.android.hk.auth

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.trips.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.security.GeneralSecurityException
import java.security.ProviderException
import java.time.DateTimeException

/** Display-only. Do not mount a live trip screen or request a new device key during recovery. */
internal sealed interface SavedBook {
    data object Loading : SavedBook
    data object Unreadable : SavedBook
    data object Expired : SavedBook
    class Loaded(val copy: OfflineCopy?) : SavedBook
}

internal fun readSessionBook(owner: HkClient, open: () -> OfflineCopy?): SavedBook {
    if (!owner.isCurrent()) return SavedBook.Expired
    val result = try {
        SavedBook.Loaded(open())
    } catch (_: GeneralSecurityException) {
        SavedBook.Unreadable
    } catch (_: ProviderException) {
        SavedBook.Unreadable
    } catch (_: IOException) {
        SavedBook.Unreadable
    } catch (_: IllegalArgumentException) {
        SavedBook.Unreadable
    } catch (_: IllegalStateException) {
        SavedBook.Unreadable
    } catch (_: DateTimeException) {
        SavedBook.Unreadable
    }
    return if (owner.isCurrent()) result else SavedBook.Expired
}

@Composable
internal fun SessionRoadbook(client: HkClient, language: String, onBack: () -> Unit) = key(client) {
    BackHandler(onBack = onBack)
    val directory = LocalContext.current.noBackupFilesDir
    val result by produceState<SavedBook>(SavedBook.Loading, client) {
        val loaded = withContext(Dispatchers.IO) {
            readSessionBook(client) {
                Roadbook(Trips(client), File(directory, "travel-books"), ::roadbookKey).open()
            }
        }
        value = if (client.isCurrent()) loaded else SavedBook.Expired
    }
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    Column(Modifier.fillMaxSize().padding(horizontal = 20.dp)) {
        TextButton(onClick = onBack) { Text(t("Back", "返回")) }
        Text(t("Offline roadbook", "离线路书"), style = MaterialTheme.typography.headlineMedium)
        Text(t("Saved copy · Read only", "已存副本 · 只读"), color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(14.dp))
        when (val state = if (client.isCurrent()) result else SavedBook.Expired) {
            SavedBook.Loading -> CircularProgressIndicator()
            SavedBook.Unreadable -> Text(t("Couldn’t open the saved copy.", "无法打开已存副本。"))
            SavedBook.Expired -> Text(t("Your sign-in has expired.", "登录已过期。"))
            is SavedBook.Loaded -> {
                val guide = state.copy?.guide
                if (guide == null) Text(t("No roadbook saved for this account.", "此账号尚未保存路书。"))
                else LazyColumn(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    item { Text(guide.title, style = MaterialTheme.typography.titleLarge) }
                    items(guide.days) { day ->
                        ElevatedCard(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                                Text(t("Day ${day.number}", "第 ${day.number} 天") + day.date?.let { " · $it" }.orEmpty(),
                                    style = MaterialTheme.typography.titleMedium)
                                for (stop in day.stops) {
                                    Text(stop.time?.let { "$it  " }.orEmpty() + stop.name(language == "zh"))
                                    stop.address?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
