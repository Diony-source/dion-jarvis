package com.diony.jarvis.ui

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import com.diony.jarvis.wakeword.JarvisListenService

class AssistActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        JarvisListenService.listenNow(this)
        startActivity(
            Intent(this, JarvisOverlayActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        )
        finish()
    }
}
