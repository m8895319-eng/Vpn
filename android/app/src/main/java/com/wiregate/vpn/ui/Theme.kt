package com.wiregate.vpn.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val WireBlue = Color(0xFF4F8CFF)
val WireGreen = Color(0xFF35D0A5)
val WireRed = Color(0xFFFF6B6B)
val WireBg = Color(0xFF0B1020)
val WireSurface = Color(0xFF151B2E)

private val Scheme = darkColorScheme(
    primary = WireBlue,
    secondary = WireGreen,
    error = WireRed,
    background = WireBg,
    surface = WireSurface,
    onPrimary = Color.White,
    onBackground = Color(0xFFE6EAF7),
    onSurface = Color(0xFFE6EAF7),
)

@Composable
fun WireGateTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = Scheme, content = content)
}
