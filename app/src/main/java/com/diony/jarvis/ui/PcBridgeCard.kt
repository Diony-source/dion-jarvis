package com.diony.jarvis.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.diony.jarvis.config.JarvisSettings
import com.diony.jarvis.ui.theme.JarvisColors

@Composable
fun PcBridgeCard(
    settings: JarvisSettings,
    onSavePcLink: (tailscaleHost: String, lanHost: String, port: Int, pairToken: String) -> Unit
) {
    val context = LocalContext.current
    var tailscale by remember(settings.pcTailscaleHost) { mutableStateOf(settings.pcTailscaleHost) }
    var lan by remember(settings.pcLanHost) { mutableStateOf(settings.pcLanHost) }
    var portText by remember(settings.pcPort) { mutableStateOf(settings.pcPort.toString()) }
    var token by remember(settings.pcPairToken) { mutableStateOf(settings.pcPairToken) }
    var savedMsg by remember { mutableStateOf<String?>(null) }

    Surface(
        shape = RoundedCornerShape(20.dp),
        color = JarvisColors.CardSurface,
        border = BorderStroke(1.dp, JarvisColors.BorderSubtle)
    ) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("PC Beyin Köprüsü (Tailscale & Wi-Fi)", color = JarvisColors.TextPrimary, fontSize = 16.sp, fontWeight = FontWeight.Bold)
            Text(
                "1) PC'de JARVIS_PC_BASLAT.bat'ı aç.\n" +
                    "2) Küreye sağ tık → Web Kontrol Paneli → 'Telefon Dosyası İndir'.\n" +
                    "3) Dosyayı telefona at (WhatsApp'ta kendine / USB).\n" +
                    "4) Yukarıda 'Dosyadan İçe Aktar' → dosyayı seç. Alanlar otomatik dolar.\n" +
                    "5) Evin dışında da çalışsın diye telefona ve PC'ye Tailscale kur, aynı hesapla gir.",
                color = JarvisColors.TextMuted,
                fontSize = 12.sp
            )
            OutlinedButton(
                onClick = {
                    try {
                        val intent = Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=com.tailscale.ipn"))
                            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                        context.startActivity(intent)
                    } catch (_: Exception) {
                        savedMsg = "Play Store açılamadı; mağazada 'Tailscale' aratıp kur."
                    }
                },
                modifier = Modifier.fillMaxWidth()
            ) {
                Text("Tailscale'i İndir (Play Store)", color = JarvisColors.CyanGlow, fontSize = 12.sp)
            }
            OutlinedTextField(
                value = tailscale,
                onValueChange = { tailscale = it },
                label = { Text("Tailscale IP (Dışarıdan/Arabadan)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                OutlinedTextField(
                    value = lan,
                    onValueChange = { lan = it },
                    label = { Text("Ev Wi-Fi IP") },
                    singleLine = true,
                    modifier = Modifier.weight(1.4f)
                )
                OutlinedTextField(
                    value = portText,
                    onValueChange = { portText = it },
                    label = { Text("Port") },
                    singleLine = true,
                    modifier = Modifier.weight(0.7f)
                )
            }
            OutlinedTextField(
                value = token,
                onValueChange = { token = it },
                label = { Text("Eşleştirme Kodu (Pair Token)") },
                singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth()
            )
            Button(
                onClick = {
                    val port = portText.toIntOrNull() ?: 8765
                    onSavePcLink(tailscale, lan, port, token)
                    savedMsg = "PC Köprüsü kaydedildi ve bağlantı yenilendi."
                },
                modifier = Modifier.fillMaxWidth(),
                colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.CardElevated)
            ) {
                Text("PC Bağlantısını Kaydet & Bağlan", color = JarvisColors.CyanGlow, fontWeight = FontWeight.SemiBold)
            }
            savedMsg?.let { Text(it, color = JarvisColors.EmeraldOk, fontSize = 12.sp) }
        }
    }
}
