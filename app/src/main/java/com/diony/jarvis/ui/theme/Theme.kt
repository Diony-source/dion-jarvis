package com.diony.jarvis.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

object JarvisColors {
    val ObsidianBg = Color(0xFF0A0E14)
    val CardSurface = Color(0xFF131B26)
    val CardElevated = Color(0xFF1A2535)
    val CyanAccent = Color(0xFF38BDF8)
    val CyanGlow = Color(0xFF22D3EE)
    val EmeraldOk = Color(0xFF22C55E)
    val AmberWarn = Color(0xFFF59E0B)
    val CoralAlert = Color(0xFFFB7185)
    val TextPrimary = Color(0xFFF1F5F9)
    val TextMuted = Color(0xFF94A3B8)
    val BorderSubtle = Color(0xFF243244)
}

private val JarvisDarkScheme = darkColorScheme(
    primary = JarvisColors.CyanAccent,
    onPrimary = JarvisColors.ObsidianBg,
    secondary = JarvisColors.CyanGlow,
    background = JarvisColors.ObsidianBg,
    surface = JarvisColors.CardSurface,
    surfaceVariant = JarvisColors.CardElevated,
    onBackground = JarvisColors.TextPrimary,
    onSurface = JarvisColors.TextPrimary,
    onSurfaceVariant = JarvisColors.TextMuted,
    error = JarvisColors.CoralAlert
)

@Composable
fun DionJarvisTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = JarvisDarkScheme,
        content = content
    )
}
