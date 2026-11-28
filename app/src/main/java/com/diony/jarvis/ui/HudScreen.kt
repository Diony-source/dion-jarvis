package com.diony.jarvis.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.diony.jarvis.config.JarvisSettings
import com.diony.jarvis.ui.theme.JarvisColors
import com.diony.jarvis.wakeword.JarvisHudState
import java.util.Locale

@Composable
fun HudScreen(
    hud: JarvisHudState,
    settings: JarvisSettings,
    onToggleGuard: (Boolean) -> Unit,
    onListenNow: () -> Unit,
    onSimulateCommand: (String) -> Unit,
    onThresholdChanged: (Float) -> Unit,
    onConfirmDraft: () -> Unit,
    onCancelDraft: () -> Unit
) {
    var simText by remember { mutableStateOf("") }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        Surface(
            shape = RoundedCornerShape(20.dp),
            color = JarvisColors.CardSurface,
            border = BorderStroke(
                1.dp,
                if (hud.serviceRunning) JarvisColors.CyanAccent.copy(alpha = 0.6f) else JarvisColors.BorderSubtle
            )
        ) {
            Column(modifier = Modifier.padding(16.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "\"Hey Jarvis\" Kalkanı",
                            color = JarvisColors.TextPrimary,
                            fontSize = 18.sp,
                            fontWeight = FontWeight.Bold
                        )
                        Text(
                            text = "${phaseLabel(hud.voicePhase)} • Skor: ${String.format(Locale.US, "%.2f", hud.lastWakeScore)}",
                            color = if (hud.serviceRunning) JarvisColors.CyanGlow else JarvisColors.TextMuted,
                            fontSize = 13.sp
                        )
                        Text(
                            text = "${hud.pcHostLabel} • Kuyruk: ${hud.offlineQueueCount}",
                            color = if (hud.pcConnected) JarvisColors.EmeraldOk else JarvisColors.TextMuted,
                            fontSize = 12.sp
                        )
                    }
                    Switch(checked = hud.serviceRunning, onCheckedChange = onToggleGuard)
                }

                hud.statusError?.let { err ->
                    Spacer(modifier = Modifier.height(8.dp))
                    Text(text = err, color = JarvisColors.CoralAlert, fontSize = 13.sp)
                }

                Spacer(modifier = Modifier.height(10.dp))
                Text(
                    text = "Uyanma Hassasiyeti (${String.format(Locale.US, "%.2f", settings.wakeWordThreshold)} — düşük değer daha kolay uyandırır)",
                    color = JarvisColors.TextMuted,
                    fontSize = 12.sp
                )
                Slider(
                    value = settings.wakeWordThreshold,
                    onValueChange = onThresholdChanged,
                    valueRange = 0.08f..0.45f
                )
            }
        }

        Button(
            onClick = onListenNow,
            modifier = Modifier
                .fillMaxWidth()
                .height(64.dp),
            shape = RoundedCornerShape(18.dp),
            colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.CyanAccent)
        ) {
            Icon(Icons.Rounded.Mic, contentDescription = null, tint = JarvisColors.ObsidianBg, modifier = Modifier.size(26.dp))
            Spacer(modifier = Modifier.size(10.dp))
            Text("DOKUN VE KONUŞ", color = JarvisColors.ObsidianBg, fontSize = 17.sp, fontWeight = FontWeight.Bold)
        }

        hud.pendingDraft?.let { draft ->
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = JarvisColors.CardElevated,
                border = BorderStroke(1.dp, JarvisColors.AmberWarn)
            ) {
                Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Onay Bekleyen WhatsApp Yanıtı → ${draft.senderName}", color = JarvisColors.AmberWarn, fontWeight = FontWeight.Bold, fontSize = 13.sp)
                    Text(draft.draftText, color = JarvisColors.TextPrimary, fontSize = 15.sp)
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                        OutlinedButton(onClick = onCancelDraft, modifier = Modifier.weight(1f).height(48.dp)) {
                            Text("İPTAL", color = JarvisColors.CoralAlert)
                        }
                        Button(
                            onClick = onConfirmDraft,
                            modifier = Modifier.weight(1f).height(48.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.EmeraldOk)
                        ) {
                            Text("GÖNDER", color = JarvisColors.ObsidianBg, fontWeight = FontWeight.Bold)
                        }
                    }
                }
            }
        }

        Surface(shape = RoundedCornerShape(18.dp), color = JarvisColors.CardSurface) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Komut Simülatörü (Yazarak Test)", color = JarvisColors.TextPrimary, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    OutlinedTextField(
                        value = simText,
                        onValueChange = { simText = it },
                        placeholder = { Text("Ör: Eren abimi hoparlörde ara") },
                        singleLine = true,
                        modifier = Modifier.weight(1f)
                    )
                    IconButton(onClick = {
                        if (simText.isNotBlank()) {
                            onSimulateCommand(simText)
                            simText = ""
                        }
                    }) {
                        Icon(Icons.AutoMirrored.Rounded.Send, contentDescription = "Gönder", tint = JarvisColors.CyanAccent)
                    }
                }
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    listOf(
                        "Saat ve şarj kaç",
                        "Not al yarın Eren abiyle görüş",
                        "Eren abimi hoparlörde ara",
                        "Son mesajı oku",
                        "Cevap yaz yoldayım"
                    ).forEach { chip ->
                        AssistChip(
                            onClick = { onSimulateCommand(chip) },
                            label = { Text(chip, fontSize = 12.sp) }
                        )
                    }
                }
            }
        }

        Surface(shape = RoundedCornerShape(18.dp), color = JarvisColors.CardSurface) {
            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Son Jarvis Yanıtı", color = JarvisColors.CyanGlow, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                Text(hud.lastJarvisReply, color = JarvisColors.TextPrimary, fontSize = 15.sp)
                if (hud.history.isNotEmpty()) {
                    Spacer(modifier = Modifier.height(4.dp))
                    Text("Geçmiş", color = JarvisColors.TextMuted, fontSize = 12.sp)
                    hud.history.take(4).forEach { item ->
                        Text("• ${item.userText} → ${item.jarvisReply}", color = JarvisColors.TextMuted, fontSize = 12.sp)
                    }
                }
            }
        }

        PcScreenPeekCard(settings = settings)
    }
}
