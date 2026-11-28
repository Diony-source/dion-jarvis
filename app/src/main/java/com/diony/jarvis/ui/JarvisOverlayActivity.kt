package com.diony.jarvis.ui

import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import com.diony.jarvis.ui.theme.DionJarvisTheme
import com.diony.jarvis.wakeword.JarvisHudBus
import com.diony.jarvis.wakeword.JarvisListenService
import com.diony.jarvis.wakeword.JarvisVoicePhase
import kotlinx.coroutines.delay

class JarvisOverlayActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setShowWhenLocked(true)
        setTurnScreenOn(true)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        setContent {
            DionJarvisTheme {
                val hud by JarvisHudBus.state.collectAsState()

                LaunchedEffect(hud.voicePhase, hud.pendingDraft) {
                    if (hud.voicePhase == JarvisVoicePhase.WAITING_WAKE_WORD && hud.pendingDraft == null) {
                        delay(2200L)
                        finish()
                    }
                }

                OverlaySheet(
                    hud = hud,
                    onConfirmDraft = { JarvisListenService.confirmDraft(this) },
                    onCancelDraft = { JarvisListenService.cancelDraft(this) },
                    onDismiss = { finish() }
                )
            }
        }
    }
}
