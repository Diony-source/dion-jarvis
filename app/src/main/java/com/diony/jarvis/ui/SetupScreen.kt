package com.diony.jarvis.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.diony.jarvis.ai.GeminiClient
import com.diony.jarvis.config.JarvisSettings
import com.diony.jarvis.ui.theme.JarvisColors
import com.diony.jarvis.update.AppUpdater
import kotlinx.coroutines.launch

@Composable
fun SetupScreen(
    settings: JarvisSettings,
    statusBanner: String?,
    onSaveSettings: (userName: String, apiKey: String, announceCalls: Boolean, lockScreen: Boolean) -> Unit,
    onSavePcLink: (tailscaleHost: String, lanHost: String, port: Int, pairToken: String) -> Unit,
    onQuickPaired: (JarvisSettings) -> Unit,
    onImportJsonFile: () -> Unit,
    onExportTemplateFile: () -> Unit
) {
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current
    val scope = rememberCoroutineScope()
    val geminiClient = remember { GeminiClient() }

    var nameInput by remember(settings.userName) { mutableStateOf(settings.userName) }
    var keyInput by remember(settings.geminiApiKey) { mutableStateOf(settings.geminiApiKey) }
    var showKey by remember { mutableStateOf(false) }
    var announceCalls by remember(settings.announceIncomingCalls) { mutableStateOf(settings.announceIncomingCalls) }
    var lockScreen by remember(settings.listenOnLockScreen) { mutableStateOf(settings.listenOnLockScreen) }
    var testStatus by remember { mutableStateOf<String?>(null) }
    var testing by remember { mutableStateOf(false) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        Surface(shape = RoundedCornerShape(20.dp), color = JarvisColors.CardSurface) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Hızlı Kurulum & Ücretsiz Gemini API", color = JarvisColors.TextPrimary, fontSize = 17.sp, fontWeight = FontWeight.Bold)
                Text(
                    "Arama, hoparlör ve WhatsApp okuma/yanıtlama API anahtarsız çalışır. Genel sorular için ücretsiz Google AI Studio anahtarını buraya ekle.",
                    color = JarvisColors.TextMuted,
                    fontSize = 13.sp
                )

                OutlinedTextField(
                    value = nameInput,
                    onValueChange = { nameInput = it },
                    label = { Text("Hitap İsmi (Ör: Dion veya arkadaşının adı)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )

                OutlinedTextField(
                    value = keyInput,
                    onValueChange = { keyInput = it },
                    label = { Text("Gemini API Anahtarı (${settings.maskedApiKey()})") },
                    singleLine = true,
                    visualTransformation = if (showKey) VisualTransformation.None else PasswordVisualTransformation(),
                    modifier = Modifier.fillMaxWidth()
                )

                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    OutlinedButton(
                        onClick = {
                            context.startActivity(
                                Intent(Intent.ACTION_VIEW, Uri.parse("https://aistudio.google.com/apikey"))
                                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                            )
                        },
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 10.dp),
                        modifier = Modifier.weight(1.1f)
                    ) {
                        Text("1. Anahtar Al", fontSize = 12.sp, maxLines = 1, softWrap = false)
                    }
                    OutlinedButton(
                        onClick = {
                            val pasted = clipboard.getText()?.text?.trim().orEmpty()
                            if (pasted.isNotEmpty()) keyInput = pasted
                        },
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 10.dp),
                        modifier = Modifier.weight(1f)
                    ) {
                        Text("2. Yapıştır", fontSize = 12.sp, maxLines = 1, softWrap = false)
                    }
                    OutlinedButton(
                        onClick = { showKey = !showKey },
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 10.dp),
                        modifier = Modifier.weight(0.8f)
                    ) {
                        Text(if (showKey) "Gizle" else "Göster", fontSize = 12.sp, maxLines = 1, softWrap = false)
                    }
                }

                Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                    Button(
                        onClick = {
                            onSaveSettings(nameInput, keyInput, announceCalls, lockScreen)
                            testStatus = "Ayarlar cihaza şifreli olarak kaydedildi."
                        },
                        modifier = Modifier.weight(1f).height(48.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.CyanAccent)
                    ) {
                        Text("Kaydet", color = JarvisColors.ObsidianBg, fontWeight = FontWeight.Bold)
                    }
                    OutlinedButton(
                        onClick = {
                            testing = true
                            testStatus = "Gemini test ediliyor..."
                            scope.launch {
                                val res = geminiClient.testConnection(keyInput)
                                testStatus = when (res) {
                                    is GeminiClient.ApiResult.Success -> "Başarılı: ${res.text}"
                                    is GeminiClient.ApiResult.Error -> "Hata: ${res.message}"
                                }
                                testing = false
                            }
                        },
                        enabled = !testing,
                        modifier = Modifier.weight(1f).height(48.dp)
                    ) {
                        Text(if (testing) "Test..." else "3. Bağlantıyı Test Et", fontSize = 12.sp)
                    }
                }

                testStatus?.let { msg ->
                    val ok = msg.startsWith("Başarılı") || msg.startsWith("Ayarlar")
                    Text(msg, color = if (ok) JarvisColors.EmeraldOk else JarvisColors.CoralAlert, fontSize = 13.sp)
                }
            }
        }

        Surface(
            shape = RoundedCornerShape(20.dp),
            color = JarvisColors.CardSurface,
            border = BorderStroke(1.dp, JarvisColors.BorderSubtle)
        ) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Arkadaş Paylaşımı (Kurulum Dosyası)", color = JarvisColors.TextPrimary, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                Text(
                    "Arkadaşına APK ile birlikte boş kurulum şablonu (jarvis-kurulum-ornegi.json) atabilirsin. Anahtarını dosyaya yazıp buradan tek dokunuşla içeri aktarabilir.",
                    color = JarvisColors.TextMuted,
                    fontSize = 13.sp
                )
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                    OutlinedButton(onClick = onExportTemplateFile, modifier = Modifier.weight(1f)) {
                        Text("Şablon Dışa Aktar", fontSize = 12.sp)
                    }
                    Button(
                        onClick = onImportJsonFile,
                        modifier = Modifier.weight(1f),
                        colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.CardElevated)
                    ) {
                        Text("Dosyadan İçe Aktar", color = JarvisColors.CyanGlow, fontSize = 12.sp)
                    }
                }
                statusBanner?.let { banner ->
                    Text(banner, color = JarvisColors.AmberWarn, fontSize = 13.sp)
                }
            }
        }

        PcBridgeCard(settings = settings, onSavePcLink = onSavePcLink, onQuickPaired = onQuickPaired)

        Surface(shape = RoundedCornerShape(20.dp), color = JarvisColors.CardSurface) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("Kilit ekranında arka plan dinleme", color = JarvisColors.TextPrimary, fontSize = 14.sp)
                    Switch(checked = lockScreen, onCheckedChange = {
                        lockScreen = it
                        onSaveSettings(nameInput, keyInput, announceCalls, it)
                    })
                }
                Spacer(modifier = Modifier.height(2.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("Gelen aramaları sesli duyur", color = JarvisColors.TextPrimary, fontSize = 14.sp)
                    Switch(checked = announceCalls, onCheckedChange = {
                        announceCalls = it
                        onSaveSettings(nameInput, keyInput, it, lockScreen)
                    })
                }
                OutlinedButton(
                    onClick = {
                        testStatus = "Güncelleme kontrol ediliyor..."
                        scope.launch {
                            val upd = AppUpdater.checkForUpdate(settings)
                            testStatus = if (upd == null) "Jarvis güncel." else "Yeni sürüm bulundu: v${upd.versionName} — indiriliyor..."
                            if (upd != null) testStatus = AppUpdater.downloadAndInstall(context, upd.apkUrl)
                        }
                    },
                    modifier = Modifier.fillMaxWidth()
                ) { Text("Güncellemeleri Kontrol Et (OTA)", color = JarvisColors.CyanGlow, fontSize = 12.sp) }
            }
        }
    }
}
