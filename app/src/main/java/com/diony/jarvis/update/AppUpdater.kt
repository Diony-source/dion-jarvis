package com.diony.jarvis.update

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import android.util.Log
import androidx.core.content.FileProvider
import com.diony.jarvis.BuildConfig
import com.diony.jarvis.config.JarvisSettings
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.TimeUnit

data class ApkUpdateInfo(
    val versionCode: Int,
    val versionName: String,
    val apkUrl: String,
    val sourceLabel: String
)

object AppUpdater {

    private const val TAG = "AppUpdater"
    private const val GITHUB_RELEASES_API = "https://api.github.com/repos/Diony-source/dion-jarvis/releases?per_page=5"

    private val client = OkHttpClient.Builder()
        .connectTimeout(4, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .build()

    suspend fun checkForUpdate(settings: JarvisSettings): ApkUpdateInfo? = withContext(Dispatchers.IO) {
        val current = BuildConfig.VERSION_CODE
        val hosts = listOf(settings.pcLanHost, settings.pcTailscaleHost)
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .distinct()

        for (host in hosts) {
            val base = "http://$host:${settings.pcPort}"
            checkPcBridge("$base/api/apk/latest", "$base/api/apk/download", current)?.let { return@withContext it }
        }
        checkGitHubReleases(current)
    }

    private fun checkPcBridge(metaUrl: String, downloadUrl: String, currentCode: Int): ApkUpdateInfo? {
        return try {
            val req = Request.Builder().url(metaUrl).get().build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                val obj = JSONObject(resp.body?.string().orEmpty())
                val code = obj.optInt("versionCode", 0)
                val hasApk = obj.optBoolean("hasApk", false)
                if (code > currentCode && hasApk) {
                    ApkUpdateInfo(code, obj.optString("versionName", "beta"), downloadUrl, "PC Köprüsü")
                } else null
            }
        } catch (e: Exception) {
            Log.d(TAG, "PC update check skipped: ${e.javaClass.simpleName}")
            null
        }
    }

    private fun checkGitHubReleases(currentCode: Int): ApkUpdateInfo? {
        return try {
            val req = Request.Builder()
                .url(GITHUB_RELEASES_API)
                .addHeader("Accept", "application/vnd.github+json")
                .get()
                .build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                val arr = JSONArray(resp.body?.string().orEmpty())
                for (i in 0 until arr.length()) {
                    val rel = arr.getJSONObject(i)
                    val assets = rel.optJSONArray("assets") ?: continue
                    var apkUrl = ""
                    var verJsonUrl = ""
                    for (j in 0 until assets.length()) {
                        val a = assets.getJSONObject(j)
                        val name = a.optString("name", "")
                        val dl = a.optString("browser_download_url", "")
                        if (name.endsWith(".apk", true)) apkUrl = dl
                        if (name == "version.json") verJsonUrl = dl
                    }
                    if (apkUrl.isEmpty()) continue
                    val parsedMeta = if (verJsonUrl.isNotEmpty()) fetchVersionJson(verJsonUrl) else null
                    val tagName = rel.optString("tag_name", "").removePrefix("v")
                    val code = parsedMeta?.first ?: parseCodeFromTag(tagName)
                    val name = parsedMeta?.second ?: tagName
                    if (code > currentCode) {
                        return ApkUpdateInfo(code, name, apkUrl, "GitHub")
                    }
                }
                null
            }
        } catch (e: Exception) {
            Log.d(TAG, "GitHub update check skipped: ${e.javaClass.simpleName}")
            null
        }
    }

    private fun fetchVersionJson(url: String): Pair<Int, String>? {
        return try {
            client.newCall(Request.Builder().url(url).get().build()).execute().use { r ->
                if (!r.isSuccessful) return null
                val obj = JSONObject(r.body?.string().orEmpty())
                obj.optInt("versionCode", 0) to obj.optString("versionName", "")
            }
        } catch (e: Exception) {
            Log.d(TAG, "version.json fetch failed: ${e.javaClass.simpleName}")
            null
        }
    }

    private fun parseCodeFromTag(tag: String): Int {
        val m = Regex("(\\d+)\\.(\\d+)\\.(\\d+)").find(tag) ?: return 0
        return m.groupValues[1].toInt() * 10000 + m.groupValues[2].toInt() * 100 + m.groupValues[3].toInt()
    }

    suspend fun downloadAndInstall(context: Context, apkUrl: String): String = withContext(Dispatchers.IO) {
        if (!context.packageManager.canRequestPackageInstalls()) {
            withContext(Dispatchers.Main) {
                val permIntent = Intent(
                    Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:${context.packageName}")
                ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                context.startActivity(permIntent)
            }
            return@withContext "Bilinmeyen kaynaklardan uygulama yükleme iznini açıp tekrar 'Hemen Güncelle'ye bas."
        }
        return@withContext try {
            val dir = File(context.cacheDir, "updates").apply { mkdirs() }
            val outFile = File(dir, "Jarvis-beta.apk")
            val req = Request.Builder().url(apkUrl).get().build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@withContext "İndirme başarısız (HTTP ${resp.code})."
                val bytes = resp.body?.bytes() ?: return@withContext "APK dosyası boş döndü."
                outFile.writeBytes(bytes)
            }
            val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", outFile)
            val installIntent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, "application/vnd.android.package-archive")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            withContext(Dispatchers.Main) { context.startActivity(installIntent) }
            "Güncelleme indirildi, kurulum penceresi açılıyor."
        } catch (e: Exception) {
            Log.e(TAG, "OTA install failed", e)
            "Güncelleme indirilemedi: ${e.localizedMessage ?: e.javaClass.simpleName}"
        }
    }
}
