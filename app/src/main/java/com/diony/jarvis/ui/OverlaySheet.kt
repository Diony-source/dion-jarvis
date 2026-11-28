package com.diony.jarvis.ui

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.diony.jarvis.ui.theme.JarvisColors
import com.diony.jarvis.wakeword.JarvisHudState
import com.diony.jarvis.wakeword.JarvisVoicePhase

@Composable
fun OverlaySheet(
    hud: JarvisHudState,
    onConfirmDraft: () -> Unit,
    onCancelDraft: () -> Unit,
    onDismiss: () -> Unit
) {
    val pulseTransition = rememberInfiniteTransition(label = "jarvisPulse")
    val pulseScale by pulseTransition.animateFloat(
        initialValue = 0.94f,
        targetValue = 1.12f,
        animationSpec = infiniteRepeatable(tween(750), RepeatMode.Reverse),
        label = "scale"
    )

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black.copy(alpha = 0.45f)),
        contentAlignment = Alignment.BottomCenter
    ) {
        Surface(
            modifier = Modifier
                .fillMaxWidth()
                .padding(14.dp),
            shape = RoundedCornerShape(28.dp),
            color = JarvisColors.CardSurface,
            border = BorderStroke(1.5.dp, JarvisColors.CyanAccent.copy(alpha = 0.55f))
        ) {
            Column(
                modifier = Modifier.padding(20.dp),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = phaseLabel(hud.voicePhase),
                        color = JarvisColors.CyanGlow,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.SemiBold
                    )
                    IconButton(onClick = onDismiss) {
                        Icon(Icons.Rounded.Close, contentDescription = "Kapat", tint = JarvisColors.TextMuted)
                    }
                }

                Spacer(modifier = Modifier.height(8.dp))
                Box(
                    modifier = Modifier
                        .size(72.dp)
                        .scale(if (hud.voicePhase == JarvisVoicePhase.LISTENING_COMMAND) pulseScale else 1f)
                        .background(JarvisColors.CyanAccent.copy(alpha = 0.16f), CircleShape),
                    contentAlignment = Alignment.Center
                ) {
                    Icon(
                        Icons.Rounded.Mic,
                        contentDescription = null,
                        tint = JarvisColors.CyanAccent,
                        modifier = Modifier.size(34.dp)
                    )
                }

                Spacer(modifier = Modifier.height(14.dp))
                if (hud.liveTranscript.isNotBlank()) {
                    Text(
                        text = "\"${hud.liveTranscript}\"",
                        color = JarvisColors.TextPrimary,
                        fontSize = 17.sp,
                        fontWeight = FontWeight.Medium
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                }

                Text(
                    text = hud.lastJarvisReply,
                    color = JarvisColors.TextMuted,
                    fontSize = 15.sp
                )

                val draft = hud.pendingDraft
                if (draft != null) {
                    Spacer(modifier = Modifier.height(16.dp))
                    Surface(
                        shape = RoundedCornerShape(16.dp),
                        color = JarvisColors.CardElevated,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column(modifier = Modifier.padding(14.dp)) {
                            Text(
                                text = "WhatsApp Yanıt Taslağı → ${draft.senderName}",
                                color = JarvisColors.AmberWarn,
                                fontSize = 13.sp,
                                fontWeight = FontWeight.SemiBold
                            )
                            Spacer(modifier = Modifier.height(6.dp))
                            Text(text = draft.draftText, color = JarvisColors.TextPrimary, fontSize = 16.sp)
                        }
                    }
                    Spacer(modifier = Modifier.height(14.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(12.dp)
                    ) {
                        OutlinedButton(
                            onClick = onCancelDraft,
                            modifier = Modifier
                                .weight(1f)
                                .height(56.dp),
                            border = BorderStroke(1.dp, JarvisColors.CoralAlert)
                        ) {
                            Text("İPTAL", color = JarvisColors.CoralAlert, fontWeight = FontWeight.Bold)
                        }
                        Button(
                            onClick = onConfirmDraft,
                            modifier = Modifier
                                .weight(1f)
                                .height(56.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.EmeraldOk)
                        ) {
                            Text("GÖNDER", color = JarvisColors.ObsidianBg, fontWeight = FontWeight.Bold)
                        }
                    }
                }
            }
        }
    }
}

fun phaseLabel(phase: JarvisVoicePhase): String = when (phase) {
    JarvisVoicePhase.STOPPED -> "Duraklatıldı"
    JarvisVoicePhase.WAITING_WAKE_WORD -> "Hey Jarvis Bekleniyor"
    JarvisVoicePhase.LISTENING_COMMAND -> "Komut Dinleniyor"
    JarvisVoicePhase.PROCESSING -> "İşleniyor"
    JarvisVoicePhase.SPEAKING -> "Jarvis Yanıtlıyor"
}
