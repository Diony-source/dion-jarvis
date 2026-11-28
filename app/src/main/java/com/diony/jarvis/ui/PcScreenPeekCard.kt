package com.diony.jarvis.ui

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.diony.jarvis.bridge.QuickPairClient
import com.diony.jarvis.config.JarvisSettings
import com.diony.jarvis.ui.theme.JarvisColors
import kotlinx.coroutines.launch

@Composable
fun PcScreenPeekCard(settings: JarvisSettings) {
    if (!settings.hasPcConfig()) return

    val scope = rememberCoroutineScope()
    var expanded by remember { mutableStateOf(false) }
    var monitor by remember { mutableIntStateOf(1) }
    var loading by remember { mutableStateOf(false) }
    var bitmap by remember { mutableStateOf<Bitmap?>(null) }
    var errText by remember { mutableStateOf<String?>(null) }

    fun refreshPeek(targetMon: Int = monitor) {
        monitor = targetMon
        loading = true
        errText = null
        scope.launch {
            val bytes = QuickPairClient.fetchScreenPeek(settings, targetMon)
            if (bytes != null) {
                bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                if (bitmap == null) errText = "Görüntü çözümlenemedi."
            } else {
                errText = "PC ekranı şu an alınamadı (PC açık ve bağlı mı?)."
            }
            loading = false
        }
    }

    Surface(
        shape = RoundedCornerShape(18.dp),
        color = JarvisColors.CardSurface,
        border = BorderStroke(1.dp, JarvisColors.BorderSubtle)
    ) {
        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("PC Ekranına Göz At (İsteğe Bağlı)", color = JarvisColors.TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                    Text("Varsayılan kapalıdır; yalnızca açtığında anlık görüntü çeker.", color = JarvisColors.TextMuted, fontSize = 11.sp)
                }
                OutlinedButton(onClick = {
                    expanded = !expanded
                    if (expanded && bitmap == null) refreshPeek(monitor)
                }) {
                    Text(if (expanded) "Gizle" else "Göster", fontSize = 12.sp, color = JarvisColors.CyanGlow)
                }
            }

            if (expanded) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    OutlinedButton(onClick = { refreshPeek(1) }, enabled = !loading, modifier = Modifier.weight(1f)) {
                        Text(if (monitor == 1) "• Ekran 1" else "Ekran 1", fontSize = 11.sp)
                    }
                    OutlinedButton(onClick = { refreshPeek(2) }, enabled = !loading, modifier = Modifier.weight(1f)) {
                        Text(if (monitor == 2) "• Ekran 2" else "Ekran 2", fontSize = 11.sp)
                    }
                    OutlinedButton(onClick = { refreshPeek(monitor) }, enabled = !loading, modifier = Modifier.weight(1f)) {
                        Text(if (loading) "..." else "Yenile", fontSize = 11.sp, color = JarvisColors.CyanAccent)
                    }
                }
                errText?.let { Text(it, color = JarvisColors.CoralAlert, fontSize = 12.sp) }
                bitmap?.let { bmp ->
                    Image(
                        bitmap = bmp.asImageBitmap(),
                        contentDescription = "PC Ekranı",
                        contentScale = ContentScale.FillWidth,
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(max = 260.dp)
                            .clip(RoundedCornerShape(12.dp))
                    )
                }
            }
        }
    }
}
