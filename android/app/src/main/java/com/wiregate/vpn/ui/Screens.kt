package com.wiregate.vpn.ui

import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.net.VpnService
import android.os.Build
import android.util.Base64
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Android
import androidx.compose.material.icons.filled.Apps
import androidx.compose.material.icons.filled.Dashboard
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Logout
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.QrCode
import androidx.compose.material.icons.filled.Save
import androidx.compose.material.icons.filled.Send
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Shield
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.wiregate.vpn.CrashLog
import com.wiregate.vpn.Session
import com.wiregate.vpn.TunnelLog
import com.wiregate.vpn.data.Prefs
import com.wiregate.vpn.vpn.VpnState
import com.wiregate.vpn.vpn.WgVpnService
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

// ---------------------------------------------------------------- helpers

/** Remembers a callback that requests VPN permission and starts the tunnel. */
@Composable
fun rememberConnectVpn(): (cfgText: String, name: String) -> Unit {
    val context = LocalContext.current
    var pending by remember { mutableStateOf<Pair<String, String>?>(null) }
    val launcher = rememberLauncherForActivityResult(
        ActivityResultContracts.StartActivityForResult(),
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            pending?.let { (cfg, name) -> launchVpn(context, cfg, name) }
        }
        pending = null
    }
    return { cfg, name ->
        val prep = VpnService.prepare(context)
        if (prep != null) {
            pending = cfg to name
            launcher.launch(prep)
        } else {
            launchVpn(context, cfg, name)
        }
    }
}

fun launchVpn(context: Context, cfgText: String, name: String) {
    val prefs = Prefs(context)
    runCatching {
        prefs.lastConfig = cfgText
        prefs.lastConfigName = name
    }
    val intent = Intent(context, WgVpnService::class.java)
        .setAction(WgVpnService.ACTION_CONNECT)
        .putExtra(WgVpnService.EXTRA_CONFIG, cfgText)
        .putExtra(WgVpnService.EXTRA_NAME, name)
    try {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            context.startForegroundService(intent)
        } else {
            context.startService(intent)
        }
    } catch (t: Throwable) {
        VpnState.status(
            VpnState.Status.ERROR,
            "Cannot start VPN service: ${t.javaClass.simpleName}: ${t.message}",
        )
    }
}

fun stopVpn(context: Context) {
    runCatching {
        context.startService(
            Intent(context, WgVpnService::class.java).setAction(WgVpnService.ACTION_DISCONNECT),
        )
    }
}

fun humanBytes(n: Long): String {
    if (n < 1024) return "$n B"
    val units = arrayOf("KB", "MB", "GB", "TB")
    var v = n.toDouble() / 1024
    var i = 0
    while (v >= 1024 && i < units.size - 1) {
        v /= 1024
        i++
    }
    return String.format("%.1f %s", v, units[i])
}

// ------------------------------------------------------------------ login

@Composable
fun LoginScreen(onLoggedIn: () -> Unit) {
    val context = LocalContext.current
    var url by remember {
        mutableStateOf(Session.prefs.panelUrl.ifEmpty { "http://10.0.2.2:8080" })
    }
    var user by remember { mutableStateOf("admin") }
    var pass by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(24.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Icon(
            Icons.Default.Shield,
            contentDescription = null,
            tint = MaterialTheme.colorScheme.primary,
            modifier = Modifier.size(72.dp),
        )
        Spacer(Modifier.height(8.dp))
        Text("WireGate VPN", style = MaterialTheme.typography.headlineMedium)
        Text(
            "Your keys · Your traffic · Your server",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.secondary,
        )
        Spacer(Modifier.height(24.dp))
        OutlinedTextField(
            value = url,
            onValueChange = { url = it },
            label = { Text("Panel URL") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(12.dp))
        OutlinedTextField(
            value = user,
            onValueChange = { user = it },
            label = { Text("Username") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(12.dp))
        OutlinedTextField(
            value = pass,
            onValueChange = { pass = it },
            label = { Text("Password") },
            singleLine = true,
            visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
            modifier = Modifier.fillMaxWidth(),
        )
        error?.let {
            Spacer(Modifier.height(12.dp))
            Text(it, color = MaterialTheme.colorScheme.error, textAlign = TextAlign.Center)
        }
        Spacer(Modifier.height(20.dp))
        Button(
            onClick = {
                busy = true
                error = null
                scope.launch {
                    try {
                        withContext(Dispatchers.IO) {
                            Session.login(context, url, user, pass)
                        }
                        onLoggedIn()
                    } catch (e: Exception) {
                        error = e.message ?: "Login failed"
                    } finally {
                        busy = false
                    }
                }
            },
            enabled = !busy,
            modifier = Modifier.fillMaxWidth().height(48.dp),
        ) {
            if (busy) {
                CircularProgressIndicator(
                    Modifier.size(20.dp),
                    color = MaterialTheme.colorScheme.onPrimary,
                    strokeWidth = 2.dp,
                )
            } else {
                Text("Sign in")
            }
        }
        Spacer(Modifier.height(12.dp))
        Text(
            "Emulator default: http://10.0.2.2:8080\nDevice: http://<your-server>:8080",
            style = MaterialTheme.typography.bodySmall,
            textAlign = TextAlign.Center,
            color = MaterialTheme.colorScheme.onSurface.copy(alpha = 0.6f),
        )
    }
}

// ------------------------------------------------------------ vpn screen

@Composable
fun VpnScreen() {
    val context = LocalContext.current
    val connect = rememberConnectVpn()
    val vpn by VpnState.state.collectAsState()
    var configs by remember { mutableStateOf(Session.prefs.savedConfigs()) }

    Column(Modifier.fillMaxSize()) {
        Card(
            Modifier.fillMaxWidth().padding(16.dp),
            colors = CardDefaults.cardColors(
                containerColor = when (vpn.status) {
                    VpnState.Status.CONNECTED ->
                        MaterialTheme.colorScheme.secondary.copy(alpha = 0.15f)
                    VpnState.Status.ERROR ->
                        MaterialTheme.colorScheme.error.copy(alpha = 0.15f)
                    else -> MaterialTheme.colorScheme.surface
                },
            ),
        ) {
            Column(Modifier.padding(16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(
                        when (vpn.status) {
                            VpnState.Status.CONNECTED -> Icons.Default.Shield
                            VpnState.Status.ERROR -> Icons.Default.Lock
                            else -> Icons.Default.Home
                        },
                        contentDescription = null,
                        tint = when (vpn.status) {
                            VpnState.Status.CONNECTED -> MaterialTheme.colorScheme.secondary
                            VpnState.Status.ERROR -> MaterialTheme.colorScheme.error
                            else -> MaterialTheme.colorScheme.primary
                        },
                        modifier = Modifier.size(32.dp),
                    )
                    Spacer(Modifier.width(12.dp))
                    Column {
                        Text(
                            when (vpn.status) {
                                VpnState.Status.CONNECTED -> "Connected"
                                VpnState.Status.CONNECTING -> "Connecting…"
                                VpnState.Status.ERROR -> "Error"
                                VpnState.Status.DISCONNECTED -> "Disconnected"
                            },
                            style = MaterialTheme.typography.titleLarge,
                        )
                        Text(
                            vpn.endpoint.ifEmpty { vpn.sessionName },
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                }
                if (vpn.status == VpnState.Status.CONNECTED) {
                    Spacer(Modifier.height(12.dp))
                    Row(
                        Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Stat("↑ Sent", humanBytes(vpn.txBytes))
                        Stat("↓ Received", humanBytes(vpn.rxBytes))
                        Stat(
                            "Handshake",
                            if (vpn.lastHandshakeMs > 0)
                                "${(System.currentTimeMillis() - vpn.lastHandshakeMs) / 1000}s ago"
                            else "—",
                        )
                    }
                }
                if (vpn.status == VpnState.Status.ERROR && vpn.error.isNotEmpty()) {
                    Spacer(Modifier.height(8.dp))
                    Text(
                        vpn.error,
                        color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                Spacer(Modifier.height(12.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (vpn.status == VpnState.Status.CONNECTED ||
                        vpn.status == VpnState.Status.CONNECTING
                    ) {
                        Button(
                            onClick = { stopVpn(context) },
                            colors = ButtonDefaults.buttonColors(
                                containerColor = MaterialTheme.colorScheme.error,
                            ),
                        ) {
                            Icon(Icons.Default.Stop, null, Modifier.size(18.dp))
                            Spacer(Modifier.width(6.dp))
                            Text("Disconnect")
                        }
                    } else {
                        Text(
                            "Pick a saved config below to connect",
                            style = MaterialTheme.typography.bodySmall,
                            modifier = Modifier.align(Alignment.CenterVertically),
                        )
                    }
                }
            }
        }

        if (configs.isEmpty()) {
            Column(
                Modifier.fillMaxSize().padding(32.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center,
            ) {
                Icon(
                    Icons.Default.Download, null, Modifier.size(48.dp),
                    tint = MaterialTheme.colorScheme.primary,
                )
                Spacer(Modifier.height(12.dp))
                Text("No saved configs yet", style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.height(4.dp))
                Text(
                    "Open Users → your devices → \"Save\" to store a device config here.",
                    style = MaterialTheme.typography.bodySmall,
                    textAlign = TextAlign.Center,
                )
            }
        } else {
            LazyColumn(
                Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 16.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(configs, key = { it.id }) { cfg ->
                    Card(Modifier.fillMaxWidth()) {
                        Row(
                            Modifier.padding(12.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Icon(
                                Icons.Default.Android, null,
                                tint = MaterialTheme.colorScheme.primary,
                            )
                            Spacer(Modifier.width(12.dp))
                            Column(Modifier.weight(1f)) {
                                Text(cfg.name, style = MaterialTheme.typography.titleMedium)
                                Text(
                                    "${cfg.user} · ${cfg.endpoint}",
                                    style = MaterialTheme.typography.bodySmall,
                                )
                            }
                            TextButton(onClick = {
                                connect(cfg.config, "WireGate · ${cfg.name}")
                            }) {
                                Icon(Icons.Default.PlayArrow, null, Modifier.size(18.dp))
                                Text("Connect")
                            }
                            IconButton(onClick = {
                                Session.prefs.removeConfig(cfg.id)
                                configs = Session.prefs.savedConfigs()
                            }) {
                                Icon(
                                    Icons.Default.Delete, "Remove",
                                    tint = MaterialTheme.colorScheme.error,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Stat(label: String, value: String) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Text(
            value,
            style = MaterialTheme.typography.titleMedium,
            color = MaterialTheme.colorScheme.primary,
        )
        Text(label, style = MaterialTheme.typography.bodySmall)
    }
}

// -------------------------------------------------------------- users

@Composable
fun UsersScreen() {
    val scope = rememberCoroutineScope()
    val connect = rememberConnectVpn()
    var users by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var qrB64 by remember { mutableStateOf<String?>(null) }
    var qrTitle by remember { mutableStateOf("") }
    var toast by remember { mutableStateOf<String?>(null) }

    fun reload() {
        loading = true
        scope.launch {
            try {
                val list = withContext(Dispatchers.IO) {
                    Session.api?.users()?.let { arr ->
                        (0 until arr.length()).map { arr.getJSONObject(it) }
                    } ?: emptyList()
                }
                users = list
                error = null
            } catch (e: Exception) {
                error = e.message
            } finally {
                loading = false
            }
        }
    }

    LaunchedEffect(Unit) { reload() }

    Column(Modifier.fillMaxSize()) {
        toast?.let {
            Text(
                it,
                Modifier.fillMaxWidth().padding(horizontal = 16.dp),
                color = MaterialTheme.colorScheme.secondary,
                style = MaterialTheme.typography.bodySmall,
            )
        }
        when {
            loading -> Column(
                Modifier.fillMaxSize(),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center,
            ) { CircularProgressIndicator() }

            error != null -> Column(
                Modifier.fillMaxSize().padding(24.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center,
            ) {
                Text(
                    error ?: "",
                    color = MaterialTheme.colorScheme.error,
                    textAlign = TextAlign.Center,
                )
                Spacer(Modifier.height(12.dp))
                Button(onClick = { reload() }) { Text("Retry") }
            }

            else -> LazyColumn(
                Modifier.fillMaxSize(),
                contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(users) { u ->
                    UserCard(
                        user = u,
                        onConnect = { devName, cfg -> connect(cfg, "WireGate · $devName") },
                        onQr = { title, b64 -> qrTitle = title; qrB64 = b64 },
                        onSaved = { toast = it },
                        onReload = { reload() },
                    )
                }
            }
        }
    }

    qrB64?.let { b64 ->
        AlertDialog(
            onDismissRequest = { qrB64 = null },
            title = { Text(qrTitle) },
            text = {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    val bmp = remember(b64) {
                        try {
                            val bytes = Base64.decode(
                                b64.substringAfter("base64,"), Base64.DEFAULT,
                            )
                            BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                        } catch (e: Exception) {
                            null
                        }
                    }
                    if (bmp != null) {
                        Image(
                            bitmap = bmp.asImageBitmap(),
                            contentDescription = "QR",
                            modifier = Modifier.size(240.dp),
                        )
                    } else {
                        Text("QR decode failed")
                    }
                    Spacer(Modifier.height(8.dp))
                    Text(
                        "Scan with the official WireGuard app",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = { qrB64 = null }) { Text("Close") }
            },
        )
    }
}

@Composable
private fun UserCard(
    user: JSONObject,
    onConnect: (name: String, cfg: String) -> Unit,
    onQr: (title: String, b64: String) -> Unit,
    onSaved: (String) -> Unit,
    onReload: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var expanded by remember { mutableStateOf(false) }
    var devices by remember { mutableStateOf<List<JSONObject>>(emptyList()) }

    LaunchedEffect(expanded) {
        if (expanded && devices.isEmpty()) {
            try {
                devices = withContext(Dispatchers.IO) {
                    val full = Session.api?.user(user.getInt("id")) ?: return@withContext emptyList()
                    val arr = full.optJSONArray("devices") ?: return@withContext emptyList()
                    (0 until arr.length()).map { arr.getJSONObject(it) }
                }
            } catch (e: Exception) {
                onSaved("Devices load failed: ${e.message}")
            }
        }
    }

    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Default.Person, null, tint = MaterialTheme.colorScheme.primary)
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(
                        user.optString("name", user.optString("username")),
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Text(
                        "role: ${user.optString("role", "user")}" +
                            if (user.optBoolean("is_active", true)) "" else " · blocked",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                TextButton(onClick = { expanded = !expanded }) {
                    Text(if (expanded) "Hide devices" else "Devices")
                }
            }
            if (expanded) {
                HorizontalDivider(Modifier.padding(vertical = 8.dp))
                if (devices.isEmpty()) {
                    Text("No devices yet", style = MaterialTheme.typography.bodySmall)
                }
                devices.forEach { dev ->
                    DeviceRow(
                        dev = dev,
                        onConnect = onConnect,
                        onQr = onQr,
                        onSaved = onSaved,
                        onReload = onReload,
                    )
                    Spacer(Modifier.height(8.dp))
                }
            }
        }
    }
}

@Composable
private fun DeviceRow(
    dev: JSONObject,
    onConnect: (name: String, cfg: String) -> Unit,
    onQr: (title: String, b64: String) -> Unit,
    onSaved: (String) -> Unit,
    onReload: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val name = dev.optString("name", "device-${dev.optInt("id")}")
    val ip = dev.optString("assigned_ip", dev.optString("ip", ""))
    val blocked = dev.optBoolean("blocked", false) ||
        dev.optString("status", "active").equals("blocked", ignoreCase = true)
    var busy by remember { mutableStateOf(false) }

    Column {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(name, style = MaterialTheme.typography.bodyLarge)
                Text(
                    ip + if (blocked) " · BLOCKED" else "",
                    style = MaterialTheme.typography.bodySmall,
                    color = if (blocked) MaterialTheme.colorScheme.error
                    else MaterialTheme.colorScheme.onSurface.copy(alpha = 0.7f),
                )
            }
            if (blocked) {
                OutlinedButton(onClick = {
                    scope.launch {
                        try {
                            withContext(Dispatchers.IO) {
                                Session.api?.setDeviceBlocked(dev.getInt("id"), false)
                            }
                            onReload()
                        } catch (e: Exception) {
                            onSaved("Unblock failed: ${e.message}")
                        }
                    }
                }) { Text("Unblock") }
            } else {
                IconButton(onClick = {
                    busy = true
                    scope.launch {
                        try {
                            val cfg = withContext(Dispatchers.IO) {
                                Session.api?.deviceConfig(dev.getInt("id"))
                            }
                            if (cfg != null) onConnect(name, cfg)
                        } catch (e: Exception) {
                            onSaved("Connect failed: ${e.message}")
                        } finally {
                            busy = false
                        }
                    }
                }) {
                    Icon(
                        Icons.Default.PlayArrow, "Connect",
                        tint = MaterialTheme.colorScheme.secondary,
                    )
                }
                IconButton(onClick = {
                    scope.launch {
                        try {
                            val b64 = withContext(Dispatchers.IO) {
                                Session.api?.deviceQrB64(dev.getInt("id"))
                            }
                            if (b64 != null) onQr(name, b64)
                        } catch (e: Exception) {
                            onSaved("QR failed: ${e.message}")
                        }
                    }
                }) {
                    Icon(
                        Icons.Default.QrCode, "QR",
                        tint = MaterialTheme.colorScheme.primary,
                    )
                }
                IconButton(onClick = {
                    scope.launch {
                        try {
                            val link = withContext(Dispatchers.IO) {
                                Session.api?.deviceVless(dev.getInt("id"))
                            } ?: return@launch
                            copyHappLink(context, link)
                            val opened = openInHapp(context, link)
                            onSaved(
                                if (opened) "Happ: link sent ✓"
                                else "Happ link copied — in Happ: + → Paste / Import clipboard",
                            )
                        } catch (e: Exception) {
                            onSaved("Happ link failed: ${e.message}")
                        }
                    }
                }) {
                    Icon(
                        Icons.Default.Send, "Happ / VLESS",
                        tint = MaterialTheme.colorScheme.tertiary,
                    )
                }
                IconButton(onClick = {
                    scope.launch {
                        try {
                            val cfg = withContext(Dispatchers.IO) {
                                Session.api?.deviceConfig(dev.getInt("id"))
                            }
                            if (cfg != null) {
                                val endpoint = Regex("Endpoint\\s*=\\s*(\\S+)")
                                    .find(cfg)?.groupValues?.get(1) ?: ""
                                Session.prefs.saveConfig(
                                    Prefs.SavedConfig(
                                        id = dev.getInt("id"),
                                        name = name,
                                        user = Session.prefs.username,
                                        endpoint = endpoint,
                                        config = cfg,
                                    ),
                                )
                                onSaved("Config saved ✓")
                            }
                        } catch (e: Exception) {
                            onSaved("Save failed: ${e.message}")
                        }
                    }
                }) {
                    Icon(Icons.Default.Save, "Save", tint = MaterialTheme.colorScheme.primary)
                }
            }
        }
        if (busy) {
            Text("Starting…", style = MaterialTheme.typography.bodySmall)
        }
    }
}

// ----------------------------------------------------------- dashboard

@Composable
fun DashboardScreen() {
    val scope = rememberCoroutineScope()
    var data by remember { mutableStateOf<JSONObject?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }

    LaunchedEffect(Unit) {
        scope.launch {
            try {
                data = withContext(Dispatchers.IO) { Session.api?.dashboard() }
                error = null
            } catch (e: Exception) {
                error = e.message
            } finally {
                loading = false
            }
        }
    }

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        when {
            loading -> Column(
                Modifier.fillMaxWidth().padding(32.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) { CircularProgressIndicator() }

            error != null -> Text(error ?: "", color = MaterialTheme.colorScheme.error)

            else -> {
                val d = data ?: return@Column
                val s = d.optJSONObject("stats") ?: d
                val metrics = listOf(
                    Triple(
                        "Active devices",
                        s.optInt("active_devices", s.optInt("device_count", 0)).toString(),
                        "",
                    ),
                    Triple("Users", s.optInt("users", s.optInt("user_count", 0)).toString(), ""),
                    Triple(
                        "Handshakes (24h)",
                        s.optInt("handshakes_24h", s.optInt("handshakes", 0)).toString(),
                        "",
                    ),
                    Triple(
                        "Transfer",
                        humanBytes(s.optLong("total_rx", 0) + s.optLong("total_tx", 0)),
                        "",
                    ),
                )
                metrics.forEach { (label, value, _) ->
                    Card(Modifier.fillMaxWidth()) {
                        Row(
                            Modifier.padding(16.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(label, style = MaterialTheme.typography.titleMedium)
                            Text(
                                value,
                                style = MaterialTheme.typography.headlineSmall,
                                color = MaterialTheme.colorScheme.primary,
                            )
                        }
                    }
                }
                val servers = d.optJSONArray("servers")
                if (servers != null && servers.length() > 0) {
                    Text("Servers", style = MaterialTheme.typography.titleMedium)
                    for (i in 0 until servers.length()) {
                        val srv = servers.getJSONObject(i)
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(12.dp)) {
                                Text(
                                    srv.optString("name", "server"),
                                    style = MaterialTheme.typography.titleSmall,
                                )
                                Text(
                                    "${srv.optString("host", "")}:${srv.optInt("port", 0)} · " +
                                        if (srv.optBoolean("enabled", true)) "enabled"
                                        else "disabled",
                                    style = MaterialTheme.typography.bodySmall,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

// ------------------------------------------------------------ settings

@Composable
fun SettingsScreen(onLogout: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var url by remember { mutableStateOf(Session.prefs.panelUrl) }
    var currentPass by remember { mutableStateOf("") }
    var newPass by remember { mutableStateOf("") }
    var msg by remember { mutableStateOf<String?>(null) }
    val vpn by VpnState.state.collectAsState()

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("Panel", style = MaterialTheme.typography.titleMedium)
        OutlinedTextField(
            value = url,
            onValueChange = { url = it },
            label = { Text("Panel URL") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Button(onClick = {
            Session.prefs.panelUrl = url
            Session.api?.baseUrl = url.trimEnd('/')
            msg = "Panel URL saved"
        }) { Text("Save URL") }

        HorizontalDivider()

        Text("Change panel password", style = MaterialTheme.typography.titleMedium)
        OutlinedTextField(
            value = currentPass,
            onValueChange = { currentPass = it },
            label = { Text("Current password") },
            visualTransformation = PasswordVisualTransformation(),
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        OutlinedTextField(
            value = newPass,
            onValueChange = { newPass = it },
            label = { Text("New password") },
            visualTransformation = PasswordVisualTransformation(),
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Button(onClick = {
            scope.launch {
                try {
                    withContext(Dispatchers.IO) {
                        Session.api?.changePassword(currentPass, newPass)
                    }
                    msg = "Password changed ✓"
                    currentPass = ""
                    newPass = ""
                } catch (e: Exception) {
                    msg = "Failed: ${e.message}"
                }
            }
        }) { Text("Change password") }

        HorizontalDivider()

        Text("Tunnel status", style = MaterialTheme.typography.titleMedium)
        Text(
            "State: ${vpn.status}\nEndpoint: ${vpn.endpoint}\n" +
                "TX ${humanBytes(vpn.txBytes)} · RX ${humanBytes(vpn.rxBytes)}",
            style = MaterialTheme.typography.bodySmall,
        )

        msg?.let {
            Text(
                it,
                color = MaterialTheme.colorScheme.secondary,
                style = MaterialTheme.typography.bodySmall,
            )
        }

        HorizontalDivider()

        var crash by remember { mutableStateOf(CrashLog.read(context)) }
        Text("Diagnostics", style = MaterialTheme.typography.titleMedium)
        Text(
            "If the app ever closes unexpectedly, the reason is stored here.",
            style = MaterialTheme.typography.bodySmall,
        )
        if (crash == null) {
            Text(
                "No crash recorded ✓",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.secondary,
            )
        } else {
            val crashText: String = crash ?: ""
            Text(
                "Last crash",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
            )
            Text(
                crashText.take(6000),
                style = MaterialTheme.typography.bodySmall,
                fontFamily = FontFamily.Monospace,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = {
                    val send = Intent(Intent.ACTION_SEND).apply {
                        type = "text/plain"
                        putExtra(Intent.EXTRA_SUBJECT, "WireGate VPN crash report")
                        putExtra(Intent.EXTRA_TEXT, crashText)
                    }
                    runCatching {
                        context.startActivity(Intent.createChooser(send, "Share crash report"))
                    }
                }) { Text("Share log") }
                OutlinedButton(onClick = {
                    CrashLog.clear(context)
                    crash = null
                }) { Text("Clear") }
            }
        }

        HorizontalDivider()

        var tunnelLog by remember { mutableStateOf(TunnelLog.read(context)) }
        Text("Tunnel log", style = MaterialTheme.typography.titleMedium)
        Text(
            "What the VPN service sent and received during the last attempt.",
            style = MaterialTheme.typography.bodySmall,
        )
        val tunnelText: String = tunnelLog ?: "empty — press Connect first, then come back here"
        Text(
            tunnelText.takeLast(4000),
            style = MaterialTheme.typography.bodySmall,
            fontFamily = FontFamily.Monospace,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = {
                val send = Intent(Intent.ACTION_SEND).apply {
                    type = "text/plain"
                    putExtra(Intent.EXTRA_SUBJECT, "WireGate VPN tunnel log")
                    putExtra(Intent.EXTRA_TEXT, tunnelText)
                }
                runCatching {
                    context.startActivity(Intent.createChooser(send, "Share tunnel log"))
                }
            }) { Text("Share log") }
            OutlinedButton(onClick = {
                TunnelLog.clear(context)
                tunnelLog = null
            }) { Text("Clear") }
            OutlinedButton(onClick = {
                tunnelLog = TunnelLog.read(context)
            }) { Text("Refresh") }
        }

        HorizontalDivider()

        Button(
            onClick = {
                stopVpn(context)
                Session.logout()
                onLogout()
            },
            colors = ButtonDefaults.buttonColors(
                containerColor = MaterialTheme.colorScheme.error,
            ),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Icon(Icons.Default.Logout, null, Modifier.size(18.dp))
            Spacer(Modifier.width(8.dp))
            Text("Log out")
        }

        Text(
            "WireGate VPN 1.3.1\nCrypto core: pure Kotlin (BLAKE2s · X25519 · " +
                "ChaCha20-Poly1305), verified against independent Python oracles " +
                "and a live kernel WireGuard handshake.",
            style = MaterialTheme.typography.bodySmall,
            textAlign = TextAlign.Center,
            color = MaterialTheme.colorScheme.onSurface.copy(alpha = 0.5f),
        )
    }
}

// ------------------------------------------------------------- shell

enum class Tab(val title: String) {
    VPN("VPN"), USERS("Users"), APPS("Apps"), DASH("Dashboard"), SETTINGS("Settings")
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MainShell(onLogout: () -> Unit) {
    var tab by remember { mutableStateOf(Tab.VPN) }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("WireGate VPN") },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.background,
                ),
            )
        },
        bottomBar = {
            NavigationBar(containerColor = MaterialTheme.colorScheme.surface) {
                NavigationBarItem(
                    selected = tab == Tab.VPN,
                    onClick = { tab = Tab.VPN },
                    icon = { Icon(Icons.Default.Shield, null) },
                    label = { Text("VPN") },
                )
                NavigationBarItem(
                    selected = tab == Tab.USERS,
                    onClick = { tab = Tab.USERS },
                    icon = { Icon(Icons.Default.Person, null) },
                    label = { Text("Users") },
                )
                NavigationBarItem(
                    selected = tab == Tab.APPS,
                    onClick = { tab = Tab.APPS },
                    icon = { Icon(Icons.Default.Apps, null) },
                    label = { Text("Apps") },
                )
                NavigationBarItem(
                    selected = tab == Tab.DASH,
                    onClick = { tab = Tab.DASH },
                    icon = { Icon(Icons.Default.Dashboard, null) },
                    label = { Text("Stats") },
                )
                NavigationBarItem(
                    selected = tab == Tab.SETTINGS,
                    onClick = { tab = Tab.SETTINGS },
                    icon = { Icon(Icons.Default.Settings, null) },
                    label = { Text("Settings") },
                )
            }
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        Column(Modifier.padding(padding)) {
            when (tab) {
                Tab.VPN -> VpnScreen()
                Tab.USERS -> UsersScreen()
                Tab.APPS -> AppsScreen()
                Tab.DASH -> DashboardScreen()
                Tab.SETTINGS -> SettingsScreen(onLogout)
            }
        }
    }
}

// ------------------------------------------------------- Happ / VLESS sidecar
//
// WireGuard needs UDP, which some mobile carriers and hosting providers drop
// entirely. VLESS + REALITY runs over TCP/443-ish and survives those networks,
// so the app hands the device's vless:// link straight to Happ (or the
// clipboard) instead of trying to tunnel it itself.

private fun copyHappLink(context: Context, link: String) {
    try {
        val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
        cm?.setPrimaryClip(ClipData.newPlainText("WireGate VLESS", link))
    } catch (e: Exception) {
        // clipboard is best-effort only
    }
}

/** Returns true when some installed app accepted the vless:// link. */
private fun openInHapp(context: Context, link: String): Boolean = try {
    val intent = Intent(Intent.ACTION_VIEW, Uri.parse(link)).apply {
        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
    context.startActivity(intent)
    true
} catch (e: Exception) {
    Toast.makeText(
        context,
        "Happ is not installed — the link is in the clipboard",
        Toast.LENGTH_LONG,
    ).show()
    false
}
