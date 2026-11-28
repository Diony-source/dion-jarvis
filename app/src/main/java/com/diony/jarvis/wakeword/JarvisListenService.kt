package com.diony.jarvis.wakeword

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.PowerManager
import android.telephony.TelephonyManager
import android.util.Log
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleService
import androidx.lifecycle.lifecycleScope
import com.diony.jarvis.JarvisApp
import com.diony.jarvis.bridge.OfflineMemoryQueue
import com.diony.jarvis.bridge.PcBridgeClient
import com.diony.jarvis.telephony.IncomingCallAnnouncer
import com.diony.jarvis.telephony.IncomingCallStore
import com.rementia.openwakeword.lib.WakeWordEngine
import com.rementia.openwakeword.lib.model.DetectionMode
import com.rementia.openwakeword.lib.model.WakeWordModel
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

class JarvisListenService : LifecycleService() {

    private val sessionMutex = Mutex()
    private lateinit var pcBridge: PcBridgeClient
    private lateinit var sessionRunner: VoiceSessionRunner
    private var wakeEngine: WakeWordEngine? = null
    private var wakeCollectJob: Job? = null
    private var callAnnouncer: IncomingCallAnnouncer? = null
    private var wakeLock: PowerManager.WakeLock? = null
    @Volatile
    private var currentCallState: Int = TelephonyManager.CALL_STATE_IDLE

    override fun onCreate() {
        super.onCreate()
        JarvisNotifications.createChannels(this)
        val settingsStore = (application as JarvisApp).settingsStore
        val offlineQueue = OfflineMemoryQueue(this)
        pcBridge = PcBridgeClient(offlineQueue, lifecycleScope) { utterance ->
            sessionRunner.executeRemoteUtterance(utterance)
        }
        sessionRunner = VoiceSessionRunner(this, lifecycleScope, settingsStore, pcBridge)
        callAnnouncer = IncomingCallAnnouncer(this, lifecycleScope) { state ->
            handleCallStateChange(state)
        }.also { it.register() }
        JarvisNotifications.observePcBridge(lifecycleScope, settingsStore, offlineQueue, pcBridge)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        super.onStartCommand(intent, flags, startId)
        val settings = (application as JarvisApp).settingsStore.current()
        pcBridge.configureAndConnect(settings)

        when (intent?.action) {
            ACTION_STOP -> {
                (application as JarvisApp).settingsStore.setServiceEnabled(false)
                stopSelfSafely()
                return START_NOT_STICKY
            }
            ACTION_LISTEN_NOW -> {
                if (!ensureForeground()) return START_NOT_STICKY
                sessionRunner.stopSpeaking()
                launchLockedTurn { sessionRunner.runVoiceInteraction(openOverlay = true) }
                return START_STICKY
            }
            ACTION_SIMULATE_TEXT -> {
                val text = intent.getStringExtra(EXTRA_TEXT).orEmpty()
                if (text.isNotBlank()) launchLockedTurn { sessionRunner.processTextCommand(text, speakAloud = true) }
                return if (JarvisHudBus.state.value.serviceRunning) START_STICKY else START_NOT_STICKY
            }
            ACTION_CONFIRM_DRAFT -> {
                launchLockedTurn { sessionRunner.resolveDraftAction(confirm = true) }
                return if (JarvisHudBus.state.value.serviceRunning) START_STICKY else START_NOT_STICKY
            }
            ACTION_CANCEL_DRAFT -> {
                launchLockedTurn { sessionRunner.resolveDraftAction(confirm = false) }
                return if (JarvisHudBus.state.value.serviceRunning) START_STICKY else START_NOT_STICKY
            }
            ACTION_RECONNECT_PC -> {
                pcBridge.disconnect()
                pcBridge.configureAndConnect(settings)
                return if (JarvisHudBus.state.value.serviceRunning) START_STICKY else START_NOT_STICKY
            }
        }

        if (!ensureForeground()) return START_NOT_STICKY
        (application as JarvisApp).settingsStore.setServiceEnabled(true)
        acquireWakeLock()
        startWakeWordLoop()
        return START_STICKY
    }

    private fun ensureForeground(): Boolean {
        val hasMic = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE && !hasMic) {
            JarvisHudBus.update { it.copy(serviceRunning = false, voicePhase = JarvisVoicePhase.STOPPED, statusError = "Önce Mikrofon iznini onaylayın.") }
            stopSelf()
            return false
        }
        val notif = JarvisNotifications.buildGuardNotification(this, "Hey Jarvis dinleniyor")
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(JarvisNotifications.NOTIFICATION_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        } else {
            startForeground(JarvisNotifications.NOTIFICATION_ID, notif)
        }
        JarvisHudBus.update { it.copy(serviceRunning = true, statusError = null) }
        return true
    }

    private fun startWakeWordLoop() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            JarvisHudBus.update { it.copy(voicePhase = JarvisVoicePhase.STOPPED, statusError = "Mikrofon izni verilmediği için 'Hey Jarvis' başlatılamadı.") }
            return
        }
        if (currentCallState != TelephonyManager.CALL_STATE_IDLE) return
        restartWakeEngine((application as JarvisApp).settingsStore.current().wakeWordThreshold)
    }

    private fun restartWakeEngine(threshold: Float) {
        wakeCollectJob?.cancel()
        wakeEngine?.release()
        val engine = WakeWordEngine(
            context = applicationContext,
            models = listOf(WakeWordModel("Hey Jarvis", "hey_jarvis_v0.1.onnx", threshold = threshold)),
            detectionMode = DetectionMode.SINGLE_BEST,
            detectionCooldownMs = 2200L
        )
        wakeEngine = engine
        try {
            engine.start()
            JarvisHudBus.update { it.copy(voicePhase = JarvisVoicePhase.WAITING_WAKE_WORD, statusError = null) }
            wakeCollectJob = lifecycleScope.launch {
                engine.detections.collect { detection ->
                    JarvisHudBus.update { it.copy(lastWakeScore = detection.score) }
                    if (!sessionMutex.isLocked && currentCallState == TelephonyManager.CALL_STATE_IDLE) {
                        sessionRunner.stopSpeaking()
                        launchLockedTurn { sessionRunner.runVoiceInteraction(openOverlay = true) }
                    }
                }
            }
        } catch (e: Exception) {
            Log.e(TAG, "WakeWordEngine start failed", e)
            JarvisHudBus.update { it.copy(voicePhase = JarvisVoicePhase.STOPPED, statusError = "Ses motoru hatası: ${e.message}") }
        }
    }

    private fun launchLockedTurn(preDelayMs: Long = 0L, block: suspend () -> Unit) {
        lifecycleScope.launch {
            sessionMutex.withLock {
                if (preDelayMs > 0L) delay(preDelayMs)
                pauseWakeEngineForMicHandoff()
                block()
                resumeWakeIfIdle()
            }
        }
    }

    private suspend fun resumeWakeIfIdle() {
        delay(250L)
        val running = JarvisHudBus.state.value.serviceRunning
        if (running && currentCallState == TelephonyManager.CALL_STATE_IDLE) {
            restartWakeEngine((application as JarvisApp).settingsStore.current().wakeWordThreshold)
        } else {
            JarvisHudBus.update { it.copy(voicePhase = JarvisVoicePhase.STOPPED) }
            if (!running) stopSelf()
        }
    }

    private suspend fun pauseWakeEngineForMicHandoff() {
        wakeCollectJob?.cancel()
        wakeEngine?.stop()
        wakeEngine?.release()
        wakeEngine = null
        delay(220L)
    }

    private fun handleCallStateChange(state: Int) {
        currentCallState = state
        when (state) {
            TelephonyManager.CALL_STATE_IDLE -> {
                IncomingCallStore.currentCaller = null
                if (JarvisHudBus.state.value.serviceRunning && !sessionMutex.isLocked) startWakeWordLoop()
            }
            TelephonyManager.CALL_STATE_RINGING -> {
                val announce = (application as JarvisApp).settingsStore.current().announceIncomingCalls
                if (announce && !sessionMutex.isLocked) {
                    launchLockedTurn(preDelayMs = 450L) {
                        sessionRunner.handleIncomingCallRing(IncomingCallStore.currentCaller)
                    }
                }
            }
            TelephonyManager.CALL_STATE_OFFHOOK -> {
                wakeCollectJob?.cancel()
                wakeEngine?.stop()
            }
        }
    }

    private fun acquireWakeLock() {
        if (wakeLock?.isHeld == true) return
        wakeLock = getSystemService(PowerManager::class.java)?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "DionJarvis::WakeWordLock")?.apply { acquire(12 * 60 * 60 * 1000L) }
    }

    private fun stopSelfSafely() {
        wakeCollectJob?.cancel()
        wakeEngine?.release()
        wakeEngine = null
        if (wakeLock?.isHeld == true) wakeLock?.release()
        JarvisHudBus.update { it.copy(serviceRunning = false, voicePhase = JarvisVoicePhase.STOPPED) }
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onDestroy() {
        callAnnouncer?.unregister(); pcBridge.disconnect(); wakeCollectJob?.cancel()
        wakeEngine?.release(); sessionRunner.release()
        if (wakeLock?.isHeld == true) wakeLock?.release()
        JarvisHudBus.update { it.copy(serviceRunning = false, voicePhase = JarvisVoicePhase.STOPPED) }
        super.onDestroy()
    }

    companion object {
        private const val TAG = "JarvisListenService"
        const val ACTION_START = "com.diony.jarvis.ACTION_START"
        const val ACTION_STOP = "com.diony.jarvis.ACTION_STOP"
        const val ACTION_LISTEN_NOW = "com.diony.jarvis.ACTION_LISTEN_NOW"
        const val ACTION_SIMULATE_TEXT = "com.diony.jarvis.ACTION_SIMULATE_TEXT"
        const val ACTION_CONFIRM_DRAFT = "com.diony.jarvis.ACTION_CONFIRM_DRAFT"
        const val ACTION_CANCEL_DRAFT = "com.diony.jarvis.ACTION_CANCEL_DRAFT"
        const val ACTION_RECONNECT_PC = "com.diony.jarvis.ACTION_RECONNECT_PC"
        const val EXTRA_TEXT = "extra_text"

        fun startGuard(context: Context) = ContextCompat.startForegroundService(context, Intent(context, JarvisListenService::class.java).setAction(ACTION_START))
        fun stopGuard(context: Context) { context.startService(Intent(context, JarvisListenService::class.java).setAction(ACTION_STOP)) }
        fun listenNow(context: Context) = ContextCompat.startForegroundService(context, Intent(context, JarvisListenService::class.java).setAction(ACTION_LISTEN_NOW))
        fun simulateCommand(context: Context, text: String) { context.startService(Intent(context, JarvisListenService::class.java).setAction(ACTION_SIMULATE_TEXT).putExtra(EXTRA_TEXT, text)) }
        fun confirmDraft(context: Context) { context.startService(Intent(context, JarvisListenService::class.java).setAction(ACTION_CONFIRM_DRAFT)) }
        fun cancelDraft(context: Context) { context.startService(Intent(context, JarvisListenService::class.java).setAction(ACTION_CANCEL_DRAFT)) }
        fun reconnectPc(context: Context) { context.startService(Intent(context, JarvisListenService::class.java).setAction(ACTION_RECONNECT_PC)) }
    }
}
