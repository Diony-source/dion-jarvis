package com.diony.jarvis.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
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
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.diony.jarvis.bridge.QuickPairClient
import com.diony.jarvis.config.JarvisSettings
import com.diony.jarvis.ui.theme.JarvisColors
import kotlinx.coroutines.launch

@Composable
fun PcBridgeCard(
    settings: JarvisSettings,
    onSavePcLink: (tailscaleHost: String, lanHost: String, port: Int, pairToken: String) -> Unit,
    onQuickPaired: (JarvisSettings) -> Unit = {}
) {
    val scope = rememberCoroutineScope()
    var jarvisId by remember(settings.pcJarvisId) { mutableStateOf(settings.pcJarvisId) }
    var pin by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var statusMsg by remember { mutableStateOf<String?>(null) }
    var statusOk by remember { mutableStateOf(true) }
    var showAdvanced by remember { mutableStateOf(false) }

    var tailscale by remember(settings.pcTailscaleHost) { mutableStateOf(settings.pcTailscaleHost) }
    var lan by remember(settings.pcLanHost) { mutableStateOf(settings.pcLanHost) }
    var portText by remember(settings.pcPort) { mutableStateOf(settings.pcPort.toString()) }
    var token by remember(settings.pcPairToken) { mutableStateOf(settings.pcPairToken) }

    Surface(
        shape = RoundedCornerShape(20.dp),
        color = JarvisColors.CardSurface,
        border = BorderStroke(1.dp, JarvisColors.BorderSubtle)
    ) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Hızlı PC Eşleştirme (Ek Program Yok)", color = JarvisColors.TextPrimary, fontSize = 16.sp, fontWeight = FontWeight.Bold)
            Text(
                "PC'de JARVIS küresine sağ tıkla → 'Telefon Eşleştir' ID & Şifresini buraya yaz. Aynı Wi-Fi'da da, dışarıda 4.5G'de de uçtan uca şifreli çalışır.",
                color = JarvisColors.TextMuted,
                fontSize = 12.sp
            )

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                OutlinedTextField(
                    value = jarvisId,
                    onValueChange = { jarvisId = it },
                    label = { Text("PC Jarvis ID (9 Hane)") },
                    placeholder = { Text("123-456-789") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    modifier = Modifier.weight(1.3f)
                )
                OutlinedTextField(
                    value = pin,
                    onValueChange = { pin = it.filter { c -> c.isDigit() }.take(6) },
                    label = { Text("6 Haneli Şifre") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    modifier = Modifier.weight(1f)
                )
            }

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                OutlinedButton(
                    onClick = {
                        busy = true
                        statusMsg = "Aynı Wi-Fi'da PC aranıyor..."
                        scope.launch {
                            val found = QuickPairClient.discoverOnLan()
                            if (found != null) {
                                jarvisId = found.jarvisId
                                lan = found.lanHost
                                portText = found.port.toString()
                                statusOk = true
                                statusMsg = "Bulundu: ${found.pcName} (${found.lanHost}). Şimdi 6 haneli şifreyi girip Eşleştir'e bas."
                            } else {
                                statusOk = false
                                statusMsg = "Aynı Wi-Fi'da PC bulunamadı; 9 haneli ID ve Şifre ile uzaktan eşleştirebilirsin."
                            }
                            busy = false
                        }
                    },
                    enabled = !busy,
                    modifier = Modifier.weight(1f)
                ) {
                    Text("Wi-Fi'da Bul", fontSize = 12.sp)
                }
                Button(
                    onClick = {
                        busy = true
                        statusOk = true
                        statusMsg = "Şifreli tünel ile PC'ye bağlanılıyor..."
                        scope.launch {
                            val res = QuickPairClient.pairWithPc(jarvisId, pin, settings)
                            statusOk = res.ok
                            statusMsg = res.message
                            if (res.ok && res.updatedSettings != null) {
                                onQuickPaired(res.updatedSettings)
                            }
                            busy = false
                        }
                    },
                    enabled = !busy,
                    modifier = Modifier.weight(1.2f),
                    colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.CyanAccent)
                ) {
                    Text(if (busy) "Bekle..." else "Tek Tuşla Eşleştir", color = JarvisColors.ObsidianBg, fontWeight = FontWeight.Bold, fontSize = 12.sp)
                }
            }

            statusMsg?.let {
                Text(it, color = if (statusOk) JarvisColors.EmeraldOk else JarvisColors.CoralAlert, fontSize = 12.sp)
            }

            OutlinedButton(
                onClick = { showAdvanced = !showAdvanced },
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(if (showAdvanced) "Gelişmiş Ağ Ayarlarını Gizle" else "Gelişmiş Ağ / Manuel IP (İsteğe Bağlı)", fontSize = 11.sp, color = JarvisColors.TextMuted)
            }

            if (showAdvanced) {
                OutlinedTextField(value = tailscale, onValueChange = { tailscale = it }, label = { Text("Tailscale IP (Opsiyonel)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    OutlinedTextField(value = lan, onValueChange = { lan = it }, label = { Text("Ev Wi-Fi IP") }, singleLine = true, modifier = Modifier.weight(1.4f))
                    OutlinedTextField(value = portText, onValueChange = { portText = it }, label = { Text("Port") }, singleLine = true, modifier = Modifier.weight(0.7f))
                }
                OutlinedTextField(
                    value = token,
                    onValueChange = { token = it },
                    label = { Text("Eşleştirme Token") },
                    singleLine = true,
                    visualTransformation = PasswordVisualTransformation(),
                    modifier = Modifier.fillMaxWidth()
                )
                Button(
                    onClick = {
                        onSavePcLink(tailscale, lan, portText.toIntOrNull() ?: 8765, token)
                        statusOk = true
                        statusMsg = "Manuel PC ayarları kaydedildi."
                    },
                    modifier = Modifier.fillMaxWidth(),
                    colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.CardElevated)
                ) {
                    Text("Manuel Ayarı Kaydet", color = JarvisColors.CyanGlow, fontWeight = FontWeight.SemiBold)
                }
            }
        }
    }
}
