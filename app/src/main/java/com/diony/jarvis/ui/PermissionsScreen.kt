package com.diony.jarvis.ui

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import com.diony.jarvis.system.XiaomiPermissionHelper
import com.diony.jarvis.telephony.JarvisAccessibilityService
import com.diony.jarvis.ui.theme.JarvisColors
import com.diony.jarvis.whatsapp.WhatsappNotificationService

@Composable
fun PermissionsScreen(
    refreshTick: Int,
    onRequestRuntimePermissions: () -> Unit
) {
    val context = LocalContext.current
    @Suppress("UNUSED_VARIABLE")
    val tick = refreshTick

    val runtimeGranted = listOfNotNull(
        Manifest.permission.RECORD_AUDIO,
        Manifest.permission.CALL_PHONE,
        Manifest.permission.ANSWER_PHONE_CALLS,
        Manifest.permission.READ_PHONE_STATE,
        Manifest.permission.READ_CONTACTS,
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) Manifest.permission.POST_NOTIFICATIONS else null
    ).all { ContextCompat.checkSelfPermission(context, it) == PackageManager.PERMISSION_GRANTED }

    val waEnabled = WhatsappNotificationService.isEnabled(context)
    val overlayEnabled = Settings.canDrawOverlays(context)
    val a11yEnabled = JarvisAccessibilityService.isEnabled(context)
    val batteryOk = XiaomiPermissionHelper.isBatteryOptimizationIgnored(context)

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        Text(
            text = "Redmi Note 11 Pro (MIUI 14) & Note 13 (HyperOS) İzin Kontrolü",
            color = JarvisColors.TextPrimary,
            fontSize = 16.sp,
            fontWeight = FontWeight.Bold
        )

        PermissionCard(
            title = "1. Mikrofon, Rehber, Arama ve Bildirim İzni",
            subtitle = "Hey Jarvis ve hoparlör aramaları için zorunlu.",
            granted = runtimeGranted,
            actionLabel = "İzinleri Ver",
            onAction = onRequestRuntimePermissions
        )

        PermissionCard(
            title = "2. WhatsApp Bildirim Okuyucu",
            subtitle = "Ban riski olmadan mesajları sesli okumak ve onaylı yanıt atmak için.",
            granted = waEnabled,
            actionLabel = "Bildirim Erişimini Aç",
            onAction = { XiaomiPermissionHelper.openNotificationListenerSettings(context) }
        )

        PermissionCard(
            title = "3. Kilit Ekranında Gösterim (Üstte Göster)",
            subtitle = "Ekran kilitliyken 'Hey Jarvis' penceresinin açılması için.",
            granted = overlayEnabled,
            actionLabel = "Üstte Göster İzni",
            onAction = { XiaomiPermissionHelper.openOverlayPermission(context) }
        )

        PermissionCard(
            title = "4. Pil Tasarrufunu Kapat (Kısıtlama Yok)",
            subtitle = "Xiaomi'nin arka planda Jarvis'i uyutmamasını sağlar.",
            granted = batteryOk,
            actionLabel = "Kısıtlamayı Kaldır",
            onAction = { XiaomiPermissionHelper.openBatteryOptimizationSettings(context) }
        )

        PermissionCard(
            title = "5. Hoparlör Asistanı (Erişilebilirlik — Önerilen)",
            subtitle = "Redmi telefonlarda arama sırasında tek komutla hoparlör düğmesine basar.",
            granted = a11yEnabled,
            actionLabel = "Erişilebilirliği Aç",
            onAction = { XiaomiPermissionHelper.openAccessibilitySettings(context) }
        )

        Surface(
            shape = RoundedCornerShape(18.dp),
            color = JarvisColors.CardSurface,
            border = BorderStroke(1.dp, JarvisColors.AmberWarn.copy(alpha = 0.5f))
        ) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    text = if (XiaomiPermissionHelper.isXiaomiFamily()) {
                        "Xiaomi / Redmi Cihaz Algılandı"
                    } else {
                        "Xiaomi / Redmi Özel Ayarlar (Gerçek Telefonda Açılır)"
                    },
                    color = JarvisColors.AmberWarn,
                    fontWeight = FontWeight.Bold,
                    fontSize = 14.sp
                )
                Text(
                    "Telefon ayarlarında 'Otomatik Başlatma' ve 'Kilit ekranında göster / Arka planda açılır pencere' seçeneklerini açmayı unutma.",
                    color = JarvisColors.TextMuted,
                    fontSize = 12.sp
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    OutlinedButton(
                        onClick = { XiaomiPermissionHelper.openXiaomiAutostart(context) },
                        modifier = Modifier.weight(1f)
                    ) {
                        Text("Otomatik Başlat", fontSize = 12.sp)
                    }
                    OutlinedButton(
                        onClick = { XiaomiPermissionHelper.openXiaomiOtherPermissions(context) },
                        modifier = Modifier.weight(1f)
                    ) {
                        Text("Diğer İzinler", fontSize = 12.sp)
                    }
                }
            }
        }
    }
}

@Composable
private fun PermissionCard(
    title: String,
    subtitle: String,
    granted: Boolean,
    actionLabel: String,
    onAction: () -> Unit
) {
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = JarvisColors.CardSurface,
        border = BorderStroke(1.dp, if (granted) JarvisColors.EmeraldOk.copy(alpha = 0.5f) else JarvisColors.BorderSubtle)
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(title, color = JarvisColors.TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                Text(subtitle, color = JarvisColors.TextMuted, fontSize = 12.sp)
            }
            if (granted) {
                Text("AÇIK", color = JarvisColors.EmeraldOk, fontWeight = FontWeight.Bold, fontSize = 12.sp)
            } else {
                Button(
                    onClick = onAction,
                    colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.CyanAccent)
                ) {
                    Text(actionLabel, color = JarvisColors.ObsidianBg, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}
