package com.wiregate.vpn.ui

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.drawable.BitmapDrawable
import android.graphics.drawable.Drawable
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.wiregate.vpn.Session
import com.wiregate.vpn.vpn.VpnState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private data class InstalledApp(
    val pkg: String,
    val label: String,
    val icon: Bitmap,
)

/** All launchable apps except ourselves (our tunnel socket is protected anyway). */
private fun loadInstalledApps(context: Context): List<InstalledApp> {
    val pm = context.packageManager
    @Suppress("DEPRECATION")
    val resolve = pm.queryIntentActivities(
        Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0,
    )
    return resolve.asSequence()
        .mapNotNull { ri ->
            val pkg = ri.activityInfo?.packageName ?: return@mapNotNull null
            pkg
        }
        .distinct()
        .filter { it != context.packageName }
        .mapNotNull { pkg ->
            val label = try {
                pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0)).toString()
            } catch (e: Exception) {
                pkg
            }
            val icon = try {
                pm.getApplicationIcon(pkg).toBitmap() ?: return@mapNotNull null
            } catch (e: Exception) {
                return@mapNotNull null
            }
            InstalledApp(pkg, label, icon)
        }
        .sortedWith(compareBy(String.CASE_INSENSITIVE_ORDER) { it: InstalledApp -> it.label })
        .toList()
}

private fun Drawable.toBitmap(): Bitmap? {
    if (this is BitmapDrawable && bitmap != null) return bitmap
    val w = intrinsicWidth
    val h = intrinsicHeight
    if (w <= 0 || h <= 0) return null
    return try {
        val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        Canvas(bmp).let { draw(it) }
        bmp
    } catch (e: Exception) {
        null
    }
}

/**
 * Split-tunneling screen: per-app switch — ON = app goes through the VPN,
 * OFF = app bypasses the tunnel (VpnService.addDisallowedApplication).
 */
@Composable
fun AppsScreen() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val vpn by VpnState.state.collectAsState()

    var apps by remember { mutableStateOf<List<InstalledApp>?>(null) }
    var bypassed by remember { mutableStateOf(Session.prefs.bypassedPackages()) }
    var query by remember { mutableStateOf("") }
    var dirty by remember { mutableStateOf(false) }

    LaunchedEffect(Unit) {
        apps = withContext(Dispatchers.IO) { loadInstalledApps(context) }
    }

    fun applyBypass(pkg: String, bypass: Boolean) {
        val next = bypassed.toMutableSet()
        if (bypass) next += pkg else next -= pkg
        bypassed = next
        Session.prefs.setBypassedPackages(next)
        dirty = true
    }

    fun resetToAllThrough() {
        bypassed = emptySet()
        Session.prefs.setBypassedPackages(emptySet())
        dirty = true
    }

    fun restartTunnel() {
        val cfg = Session.prefs.lastConfig
        if (cfg.isEmpty()) {
            dirty = false
            return
        }
        stopVpn(context)
        scope.launch {
            delay(800) // let the service tear down before reconnecting
            launchVpn(context, cfg, Session.prefs.lastConfigName)
            dirty = false
        }
    }

    Column(Modifier.fillMaxSize()) {
        // ---------------------------------------------------------- summary
        Card(
            Modifier.fillMaxWidth().padding(16.dp),
            colors = CardDefaults.cardColors(
                containerColor = MaterialTheme.colorScheme.surface,
            ),
        ) {
            Column(Modifier.padding(16.dp)) {
                Text("Split tunneling", style = MaterialTheme.typography.titleLarge)
                Spacer(Modifier.height(4.dp))
                Text(
                    if (bypassed.isEmpty()) {
                        "All apps go through the VPN"
                    } else {
                        "${bypassed.size} app(s) bypass the VPN"
                    },
                    style = MaterialTheme.typography.bodyMedium,
                )
                Text(
                    when {
                        bypassed.isEmpty() -> "Toggle an app off to send it around the tunnel."
                        vpn.status == VpnState.Status.CONNECTED ||
                            vpn.status == VpnState.Status.CONNECTING ->
                            "Restart the tunnel to apply the new selection."
                        else -> "Changes apply the next time you connect."
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurface.copy(alpha = 0.6f),
                )
                if (bypassed.isNotEmpty()) {
                    Spacer(Modifier.height(8.dp))
                    OutlinedButton(onClick = { resetToAllThrough() }) {
                        Text("Route all apps through VPN")
                    }
                }
                if (dirty &&
                    (vpn.status == VpnState.Status.CONNECTED ||
                        vpn.status == VpnState.Status.CONNECTING)
                ) {
                    Spacer(Modifier.height(8.dp))
                    Button(onClick = { restartTunnel() }) {
                        Icon(Icons.Default.Refresh, null, Modifier.size(18.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Restart tunnel to apply")
                    }
                }
            }
        }

        // ------------------------------------------------------------ search
        OutlinedTextField(
            value = query,
            onValueChange = { query = it },
            label = { Text("Search apps") },
            singleLine = true,
            leadingIcon = { Icon(Icons.Default.Search, null) },
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
        )
        Spacer(Modifier.height(8.dp))

        // -------------------------------------------------------------- list
        val current = apps
        if (current == null) {
            Column(
                Modifier.fillMaxSize(),
                verticalArrangement = Arrangement.Center,
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                CircularProgressIndicator()
                Spacer(Modifier.height(12.dp))
                Text("Loading installed apps…", style = MaterialTheme.typography.bodySmall)
            }
        } else {
            val q = query.trim()
            val visible = if (q.isEmpty()) current else current.filter {
                it.label.contains(q, ignoreCase = true) || it.pkg.contains(q, ignoreCase = true)
            }
            if (visible.isEmpty()) {
                Column(
                    Modifier.fillMaxSize().padding(32.dp),
                    verticalArrangement = Arrangement.Center,
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Text("No matching apps", style = MaterialTheme.typography.titleMedium)
                }
            } else {
                LazyColumn(
                    Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    items(visible, key = { it.pkg }) { app ->
                        val through = app.pkg !in bypassed
                        Row(
                            Modifier.fillMaxWidth().padding(vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Image(
                                bitmap = app.icon.asImageBitmap(),
                                contentDescription = null,
                                modifier = Modifier.size(36.dp),
                            )
                            Spacer(Modifier.width(12.dp))
                            Column(Modifier.weight(1f)) {
                                Text(
                                    app.label,
                                    style = MaterialTheme.typography.bodyLarge,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                Text(
                                    app.pkg,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurface.copy(alpha = 0.55f),
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                            Switch(
                                checked = through,
                                onCheckedChange = { applyBypass(app.pkg, bypass = !it) },
                            )
                        }
                    }
                }
            }
        }
    }
}
