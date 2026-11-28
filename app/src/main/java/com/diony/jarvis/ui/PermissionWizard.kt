package com.diony.jarvis.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.diony.jarvis.system.PermissionStatus
import com.diony.jarvis.system.XiaomiPermissionHelper
import com.diony.jarvis.ui.theme.JarvisColors

private data class WizardStep(
    val stepNum: Int,
    val title: String,
    val desc: String,
    val actionLabel: String,
    val restrictedHelp: Boolean,
    val onAction: () -> Unit
)

@Composable
fun PermissionWizardDialog(
    refreshTick: Int,
    onRequestRuntime: () -> Unit,
    onDismiss: () -> Unit
) {
    @Suppress("UNUSED_VARIABLE")
    val tick = refreshTick
    val context = LocalContext.current

    val step = when {
        !PermissionStatus.runtimeGranted(context) -> WizardStep(
            stepNum = 1,
            title = "Mikrofon, Arama ve Rehber",
            desc = "Sesli komut, hoparlörde arama ve rehber eşleştirme için temel izinleri onayla.",
            actionLabel = "İzinleri Ver",
            restrictedHelp = false,
            onAction = onRequestRuntime
        )
        !PermissionStatus.notificationAccess(context) -> WizardStep(
            stepNum = 2,
            title = "WhatsApp Bildirim Erişimi",
            desc = "Gelen WhatsApp mesajlarını sesli okumak ve onaylı yanıt atmak için listeden Jarvis'i aç.",
            actionLabel = "Ayarı Aç",
            restrictedHelp = true,
            onAction = { XiaomiPermissionHelper.openNotificationListenerSettings(context) }
        )
        !PermissionStatus.accessibility(context) -> WizardStep(
            stepNum = 3,
            title = "Hoparlör Asistanı (Erişilebilirlik)",
            desc = "Arama sırasında tek komutla hoparlör düğmesine basabilmek için Erişilebilirlik'ten Jarvis'i aç.",
            actionLabel = "Ayarı Aç",
            restrictedHelp = true,
            onAction = { XiaomiPermissionHelper.openAccessibilitySettings(context) }
        )
        !PermissionStatus.overlay(context) -> WizardStep(
            stepNum = 4,
            title = "Üstte Gösterme İzni",
            desc = "Ekran kilitliyken veya başka uygulama açıkken Jarvis penceresinin görünmesi için izin ver.",
            actionLabel = "Ayarı Aç",
            restrictedHelp = false,
            onAction = { XiaomiPermissionHelper.openOverlayPermission(context) }
        )
        !PermissionStatus.battery(context) -> WizardStep(
            stepNum = 5,
            title = "Pil Tasarrufu Kısıtlamasını Kaldır",
            desc = "Arka planda 'Hey Jarvis' dinlemesinin telefon tarafından kapatılmaması için kısıtlamayı kaldır.",
            actionLabel = "Ayarı Aç",
            restrictedHelp = false,
            onAction = { XiaomiPermissionHelper.openBatteryOptimizationSettings(context) }
        )
        else -> null
    } ?: return

    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = JarvisColors.CardSurface,
        title = {
            Text(
                text = "Kurulum Sihirbazı • Adım ${step.stepNum}/5\n${step.title}",
                color = JarvisColors.TextPrimary,
                fontSize = 16.sp,
                fontWeight = FontWeight.Bold
            )
        },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(step.desc, color = JarvisColors.TextMuted, fontSize = 13.sp)
                if (step.restrictedHelp) {
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = JarvisColors.ObsidianBg,
                        border = BorderStroke(1.dp, JarvisColors.AmberWarn.copy(alpha = 0.6f))
                    ) {
                        Text(
                            text = "'Kısıtlanmış ayar' uyarısı çıkarsa:\n" +
                                "1) Önce 'Ayarı Aç' ile açmayı bir kez dene.\n" +
                                "2) Aşağıdaki 'Uygulama Bilgisi' butonuna bas.\n" +
                                "3) Sağ üstteki ⋮ (üç nokta) → 'Kısıtlanmış ayarlara izin ver'.\n" +
                                "4) Geri dönüp tekrar aç. (Ya da PC'den TELEFON_USB_KURULUM.bat ile tek tık kur.)",
                            color = JarvisColors.AmberWarn,
                            fontSize = 12.sp,
                            modifier = Modifier.padding(10.dp)
                        )
                    }
                }
            }
        },
        confirmButton = {
            Column(
                modifier = Modifier.fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                Button(
                    onClick = step.onAction,
                    modifier = Modifier.fillMaxWidth(),
                    colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.CyanAccent)
                ) {
                    Text(step.actionLabel, color = JarvisColors.ObsidianBg, fontWeight = FontWeight.Bold)
                }
                if (step.restrictedHelp) {
                    OutlinedButton(
                        onClick = { XiaomiPermissionHelper.openAppDetails(context) },
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text("Uygulama Bilgisi", color = JarvisColors.CyanGlow)
                    }
                }
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("Sonra", color = JarvisColors.TextMuted)
            }
        }
    )
}
