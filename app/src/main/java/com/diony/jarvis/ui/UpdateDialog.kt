package com.diony.jarvis.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.diony.jarvis.ui.theme.JarvisColors
import com.diony.jarvis.update.ApkUpdateInfo

@Composable
fun UpdateAvailableDialog(
    info: ApkUpdateInfo,
    statusMessage: String?,
    downloading: Boolean,
    onUpdate: () -> Unit,
    onDismiss: () -> Unit
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = JarvisColors.CardSurface,
        title = {
            Text(
                text = "Yeni Güncelleme Hazır (v${info.versionName})",
                color = JarvisColors.TextPrimary,
                fontSize = 16.sp,
                fontWeight = FontWeight.Bold
            )
        },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    text = "Kaynak: ${info.sourceLabel}. Güncel sürümü doğrudan indirip yükleyebilirsin.",
                    color = JarvisColors.TextMuted,
                    fontSize = 13.sp
                )
                statusMessage?.let {
                    Text(it, color = JarvisColors.CyanGlow, fontSize = 12.sp)
                }
            }
        },
        confirmButton = {
            Button(
                onClick = onUpdate,
                enabled = !downloading,
                modifier = Modifier.fillMaxWidth(),
                colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.CyanAccent)
            ) {
                Text(
                    if (downloading) "İndiriliyor..." else "Hemen Güncelle",
                    color = JarvisColors.ObsidianBg,
                    fontWeight = FontWeight.Bold
                )
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("Sonra", color = JarvisColors.TextMuted)
            }
        }
    )
}
