package com.diony.jarvis.ui

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import androidx.core.content.ContextCompat
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Key
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.Security
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import com.diony.jarvis.JarvisApp
import com.diony.jarvis.config.ConfigFileManager
import com.diony.jarvis.system.PermissionStatus
import com.diony.jarvis.ui.theme.DionJarvisTheme
import com.diony.jarvis.ui.theme.JarvisColors
import com.diony.jarvis.update.ApkUpdateInfo
import com.diony.jarvis.update.AppUpdater
import com.diony.jarvis.wakeword.JarvisHudBus
import com.diony.jarvis.wakeword.JarvisListenService
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {

    private var resumeTick by mutableIntStateOf(0)

    private fun hasRecordAudioPermission(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED

    override fun onResume() {
        super.onResume()
        resumeTick++
    }

    @OptIn(ExperimentalMaterial3Api::class)
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val settingsStore = (application as JarvisApp).settingsStore

        setContent {
            DionJarvisTheme {
                val hud by JarvisHudBus.state.collectAsState()
                val settings by settingsStore.settings.collectAsState()
                var activeTab by remember { mutableIntStateOf(0) }
                var importStatus by remember { mutableStateOf<String?>(null) }
                var wizardDismissed by remember { mutableStateOf(false) }
                var updateInfo by remember { mutableStateOf<ApkUpdateInfo?>(null) }
                var updateStatus by remember { mutableStateOf<String?>(null) }
                var updating by remember { mutableStateOf(false) }
                val uiScope = rememberCoroutineScope()

                val permissionLauncher = rememberLauncherForActivityResult(
                    ActivityResultContracts.RequestMultiplePermissions()
                ) { results ->
                    resumeTick++
                    if (results[Manifest.permission.RECORD_AUDIO] == true && !hud.serviceRunning) {
                        JarvisListenService.startGuard(this)
                    }
                }

                val importLauncher = rememberLauncherForActivityResult(
                    ActivityResultContracts.OpenDocument()
                ) { uri ->
                    if (uri != null) {
                        val content = contentResolver.openInputStream(uri)?.bufferedReader()?.use { it.readText() }.orEmpty()
                        val parsed = ConfigFileManager.parseJson(content, settings)
                        if (parsed.settings != null) {
                            settingsStore.update { parsed.settings }
                            JarvisListenService.reconnectPc(this)
                            importStatus = parsed.errorMessage ?: "Kurulum dosyası başarıyla yüklendi."
                        } else {
                            importStatus = parsed.errorMessage
                        }
                    }
                }

                val exportLauncher = rememberLauncherForActivityResult(
                    ActivityResultContracts.CreateDocument("application/json")
                ) { uri ->
                    if (uri != null) {
                        contentResolver.openOutputStream(uri)?.bufferedWriter()?.use {
                            it.write(ConfigFileManager.buildTemplateJson())
                        }
                        importStatus = "Boş kurulum şablonu kaydedildi. Arkadaşına bu dosyayı atabilirsin."
                    }
                }

                val requestPermissionsAction = {
                    permissionLauncher.launch(PermissionStatus.runtimePermissions())
                }

                LaunchedEffect(Unit) {
                    if (!PermissionStatus.runtimeGranted(this@MainActivity)) {
                        requestPermissionsAction()
                    }
                    updateInfo = AppUpdater.checkForUpdate(settings)
                }

                updateInfo?.let { info ->
                    UpdateAvailableDialog(
                        info = info,
                        statusMessage = updateStatus,
                        downloading = updating,
                        onUpdate = {
                            updating = true
                            uiScope.launch {
                                updateStatus = AppUpdater.downloadAndInstall(this@MainActivity, info.apkUrl)
                                updating = false
                            }
                        },
                        onDismiss = { updateInfo = null }
                    )
                }

                val tick = resumeTick
                if (!wizardDismissed && tick >= 0 && !PermissionStatus.allGranted(this@MainActivity)) {
                    PermissionWizardDialog(
                        refreshTick = tick,
                        onRequestRuntime = requestPermissionsAction,
                        onDismiss = { wizardDismissed = true }
                    )
                }

                Scaffold(
                    containerColor = JarvisColors.ObsidianBg,
                    topBar = {
                        TopAppBar(
                            title = {
                                Text(
                                    "Dion Jarvis • ${settings.userName}",
                                    fontWeight = FontWeight.Bold,
                                    color = JarvisColors.TextPrimary
                                )
                            },
                            colors = TopAppBarDefaults.topAppBarColors(containerColor = JarvisColors.ObsidianBg)
                        )
                    },
                    bottomBar = {
                        NavigationBar(containerColor = JarvisColors.CardSurface) {
                            NavigationBarItem(
                                selected = activeTab == 0,
                                onClick = { activeTab = 0 },
                                icon = { Icon(Icons.Rounded.Mic, contentDescription = null) },
                                label = { Text("Komuta") }
                            )
                            NavigationBarItem(
                                selected = activeTab == 1,
                                onClick = { activeTab = 1 },
                                icon = { Icon(Icons.Rounded.Key, contentDescription = null) },
                                label = { Text("Kurulum") }
                            )
                            NavigationBarItem(
                                selected = activeTab == 2,
                                onClick = { activeTab = 2 },
                                icon = { Icon(Icons.Rounded.Security, contentDescription = null) },
                                label = { Text("İzinler") }
                            )
                        }
                    }
                ) { innerPadding ->
                    Column(
                        modifier = Modifier
                            .fillMaxSize()
                            .padding(innerPadding)
                    ) {
                        when (activeTab) {
                            0 -> HudScreen(
                                hud = hud,
                                settings = settings,
                                onToggleGuard = { enabled ->
                                    if (enabled && !hasRecordAudioPermission()) requestPermissionsAction()
                                    else if (enabled) JarvisListenService.startGuard(this@MainActivity)
                                    else JarvisListenService.stopGuard(this@MainActivity)
                                },
                                onListenNow = {
                                    if (!hasRecordAudioPermission()) requestPermissionsAction()
                                    else JarvisListenService.listenNow(this@MainActivity)
                                },
                                onSimulateCommand = { cmd -> JarvisListenService.simulateCommand(this@MainActivity, cmd) },
                                onThresholdChanged = { value -> settingsStore.update { it.copy(wakeWordThreshold = value) } },
                                onConfirmDraft = { JarvisListenService.confirmDraft(this@MainActivity) },
                                onCancelDraft = { JarvisListenService.cancelDraft(this@MainActivity) }
                            )
                            1 -> SetupScreen(
                                settings = settings,
                                statusBanner = importStatus,
                                onSaveSettings = { name, key, calls, lock ->
                                    settingsStore.update {
                                        it.copy(
                                            userName = name,
                                            geminiApiKey = key,
                                            announceIncomingCalls = calls,
                                            listenOnLockScreen = lock
                                        )
                                    }
                                },
                                onSavePcLink = { ts, lan, port, token ->
                                    settingsStore.update {
                                        it.copy(
                                            pcTailscaleHost = ts,
                                            pcLanHost = lan,
                                            pcPort = port,
                                            pcPairToken = token
                                        )
                                    }
                                    JarvisListenService.reconnectPc(this@MainActivity)
                                },
                                onImportJsonFile = { importLauncher.launch(arrayOf("application/json", "text/plain", "*/*")) },
                                onExportTemplateFile = { exportLauncher.launch("jarvis-kurulum-ornegi.json") }
                            )
                            else -> PermissionsScreen(
                                refreshTick = resumeTick,
                                onRequestRuntimePermissions = requestPermissionsAction
                            )
                        }
                    }
                }
            }
        }
    }
}
