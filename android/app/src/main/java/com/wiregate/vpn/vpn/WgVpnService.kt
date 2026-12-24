package com.wiregate.vpn.vpn

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.VpnService
import android.os.Build
import android.os.ParcelFileDescriptor
import com.wiregate.vpn.CrashLog
import com.wiregate.vpn.MainActivity
import com.wiregate.vpn.TunnelLog
import com.wiregate.vpn.R
import com.wiregate.vpn.data.Prefs
import com.wiregate.wgcore.WgConfig
import com.wiregate.wgcore.WireGuardEngine
import java.io.FileInputStream
import java.io.FileOutputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread

/**
 * The Android VPN service: owns the TUN fd, the UDP socket and the
 * pure-Kotlin WireGuard engine from :wgcore.
 */
class WgVpnService : VpnService() {

    companion object {
        const val ACTION_CONNECT = "com.wiregate.vpn.CONNECT"
        const val ACTION_DISCONNECT = "com.wiregate.vpn.DISCONNECT"
        const val EXTRA_CONFIG = "config_text"
        const val EXTRA_NAME = "display_name"
        const val CHANNEL_ID = "wiregate_vpn"
        private const val NOTIFY_ID = 1

        @Volatile
        var running: Boolean = false
            private set
    }

    private var tun: ParcelFileDescriptor? = null
    private var udp: DatagramSocket? = null
    private var engine: WireGuardEngine? = null
    private val active = AtomicBoolean(false)
    @Volatile private var peerAddr: InetAddress? = null
    private val sendCount = java.util.concurrent.atomic.AtomicInteger(0)

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        // Enter the foreground immediately: startForegroundService() gives us
        // only a few seconds, and the tunnel setup below needs more than that.
        if (intent?.action == ACTION_CONNECT) {
            val name = intent.getStringExtra(EXTRA_NAME) ?: "WireGate VPN"
            VpnState.set(
                VpnState.Snapshot(
                    status = VpnState.Status.CONNECTING,
                    sessionName = name,
                ),
            )
            runCatching { startForegroundCompat(name) }
        }
        when (intent?.action) {
            ACTION_CONNECT -> {
                val cfgText = intent.getStringExtra(EXTRA_CONFIG)
                val name = intent.getStringExtra(EXTRA_NAME) ?: "WireGate VPN"
                if (cfgText != null) {
                    // never do config parsing / socket work on the main thread
                    thread(name = "wg-connect", isDaemon = true) {
                        connect(cfgText, name)
                    }
                } else {
                    fail("Empty config")
                }
            }
            ACTION_DISCONNECT -> disconnect()
        }
        return START_STICKY
    }

    override fun onRevoke() {
        disconnect()
    }

    // ------------------------------------------------------------------ connect
    /** Any escaping Throwable is captured as an ERROR state, never a crash. */
    private fun connect(cfgText: String, displayName: String) {
        try {
            connectInner(cfgText, displayName)
        } catch (t: Throwable) {
            runCatching { CrashLog.record(this, Thread.currentThread(), t) }
            fail("Connect failed: ${t.javaClass.simpleName}: ${t.message}")
        }
    }

    /** Stops the tunnel and the service, reporting [message] as an error. */
    private fun fail(message: String) {
        teardown()
        VpnState.status(VpnState.Status.ERROR, message)
        runCatching { stopForegroundCompat() }
        stopSelf()
    }

    private fun connectInner(cfgText: String, displayName: String) {
        teardown()
        sendCount.set(0)
        peerAddr = null
        TunnelLog.line(this, "--- connect \"$displayName\" ---")

        val config = try {
            WgConfig.parse(cfgText)
        } catch (e: Exception) {
            fail("Bad config: ${e.message}")
            return
        }

        val primary = config.iface.address.split(",").first().trim()
        val (localAddr, prefixLen) = splitAddrPrefix(primary)

        // ---- TUN device
        val builder = Builder()
            .setSession(displayName)
            .setMtu(config.iface.mtu)
            .addAddress(localAddr, prefixLen)

        config.peer.allowedIps.forEach { cidr ->
            val (host, pfx) = splitAddrPrefix(cidr)
            try {
                builder.addRoute(host, pfx)
            } catch (ignored: Exception) {
                // platform rejected the route (e.g. IPv6 without v6 address) — skip
            }
        }
        config.iface.dns.forEach { dns ->
            try {
                builder.addDnsServer(dns)
            } catch (ignored: Exception) {
            }
        }
        // split tunneling: packages the user unchecked on the Apps screen
        // go around the tunnel; empty set (default) = everything through VPN
        Prefs(this).bypassedPackages().forEach { pkg ->
            try {
                builder.addDisallowedApplication(pkg)
            } catch (ignored: Exception) {
                // package was uninstalled since the list was saved — skip
            }
        }
        // block plain traffic that bypasses the tunnel when a default route is set
        if (config.peer.allowedIps.any { it == "0.0.0.0/0" || it == "::/0" }) {
            builder.setBlocking(true)
        }

        val fd = try {
            builder.establish()
        } catch (e: Exception) {
            fail("TUN establish failed: ${e.message}")
            return
        }
        if (fd == null) {
            fail("VPN permission not granted")
            return
        }

        // ---- protected UDP socket
        val resolved = try {
            InetAddress.getByName(config.peer.endpoint.substringBeforeLast(':'))
        } catch (t: Throwable) {
            fail("cannot resolve ${config.peer.endpoint}: ${t.message}")
            return
        }
        val peerPort = config.peer.endpoint.substringAfterLast(':').toIntOrNull() ?: 0
        TunnelLog.line(
            this,
            "endpoint ${config.peer.endpoint} -> ${resolved.hostAddress}:$peerPort " +
                "local=${config.iface.address} mtu=${config.iface.mtu}",
        )
        val sock = DatagramSocket()
        if (!protect(sock)) {
            fd.close()
            fail("protect(socket) failed")
            return
        }
        peerAddr = resolved
        TunnelLog.line(this, "udp socket up: local port ${sock.localPort} (protected)")

        val eng = try {
            WireGuardEngine(cfgText)
        } catch (e: Exception) {
            fd.close()
            sock.close()
            fail("Engine init failed: ${e.message}")
            return
        }

        tun = fd
        udp = sock
        engine = eng
        active.set(true)
        running = true

        VpnState.set(
            VpnState.Snapshot(
                status = VpnState.Status.CONNECTING,
                sessionName = displayName,
                endpoint = config.peer.endpoint,
            ),
        )

        // first initiation right away
        sendDatagram(eng.createInitiation(), eng, sock)

        thread(name = "wg-tun-read", isDaemon = true) { tunLoop(eng, fd, sock) }
        thread(name = "wg-udp-read", isDaemon = true) { udpLoop(eng, fd, sock) }
        thread(name = "wg-control", isDaemon = true) { controlLoop(eng, sock) }
    }

    private fun sendDatagram(wire: ByteArray, eng: WireGuardEngine, sock: DatagramSocket) {
        try {
            val addr = peerAddr ?: InetAddress.getByName(eng.endpoint).also { peerAddr = it }
            sock.send(DatagramPacket(wire, wire.size, addr, eng.endpointPortInt))
            val n = sendCount.incrementAndGet()
            if (n <= 3 || n % 25 == 0) {
                TunnelLog.line(
                    this,
                    "tx #$n ${wire.size}B -> ${addr.hostAddress}:${eng.endpointPortInt} " +
                        "type=${wire[0].toInt() and 0xff}",
                )
            }
        } catch (t: Throwable) {
            TunnelLog.line(this, "tx FAILED ${t.javaClass.simpleName}: ${t.message}")
        }
    }

    // ------------------------------------------------------------------ loops
    private fun tunLoop(eng: WireGuardEngine, fd: ParcelFileDescriptor, sock: DatagramSocket) {
        val input = FileInputStream(fd.fileDescriptor)
        val buf = ByteArray(eng.mtu)
        try {
            while (active.get()) {
                val n = input.read(buf)
                if (n <= 0) continue
                val wire = eng.wrapPacket(buf.copyOf(n))
                if (wire == null) {
                    if (sendCount.get() < 3) {
                        TunnelLog.line(this, "tun: ${n}B dropped (no session yet)")
                    }
                    continue
                }
                sendDatagram(wire, eng, sock)
            }
        } catch (e: Exception) {
            // TUN closed
        }
    }

    private fun udpLoop(eng: WireGuardEngine, fd: ParcelFileDescriptor, sock: DatagramSocket) {
        val out = FileOutputStream(fd.fileDescriptor)
        val buf = ByteArray(65535)
        try {
            while (active.get()) {
                val packet = DatagramPacket(buf, buf.size)
                try {
                    sock.receive(packet)
                } catch (e: Exception) {
                    if (!active.get()) break
                    continue
                }
                TunnelLog.line(
                    this,
                    "rx ${packet.length}B from ${packet.address?.hostAddress}:${packet.port}",
                )
                val handled = eng.handleDatagram(buf.copyOf(packet.length))
                when (handled.kind) {
                    WireGuardEngine.InputKind.DATA -> {
                        val plain = handled.packet
                        if (plain != null) {
                            try {
                                out.write(plain)
                            } catch (e: Exception) {
                                break
                            }
                        }
                    }
                    WireGuardEngine.InputKind.HANDSHAKE_COMPLETE -> {
                        TunnelLog.line(this, "handshake complete")
                        VpnState.update {
                            it.copy(
                                status = VpnState.Status.CONNECTED,
                                lastHandshakeMs = System.currentTimeMillis(),
                                error = "",
                            )
                        }
                    }
                    else -> {}
                }
            }
        } catch (e: Exception) {
            // shutdown
        }
    }

    private fun controlLoop(eng: WireGuardEngine, sock: DatagramSocket) {
        var lastKeepaliveAt = 0L
        while (active.get()) {
            try {
                Thread.sleep(400)
            } catch (e: InterruptedException) {
                break
            }
            if (!active.get()) break

            // (re)handshake when needed (initial, timeout or rekey)
            if (eng.needsHandshake()) {
                sendDatagram(eng.createInitiation(), eng, sock)
            }

            // periodic keepalive
            val keepalive = eng.keepaliveSeconds
            if (keepalive > 0 && eng.isEstablished()) {
                val now = System.currentTimeMillis()
                if (now - lastKeepaliveAt >= keepalive * 1000L) {
                    val pkt = eng.keepalive()
                    if (pkt != null) {
                        sendDatagram(pkt, eng, sock)
                        lastKeepaliveAt = now
                    }
                }
            }

            // stats for the UI
            val hs = eng.lastHandshakeMs
            VpnState.update {
                it.copy(
                    txBytes = eng.txBytes,
                    rxBytes = eng.rxBytes,
                    lastHandshakeMs = hs,
                    endpoint = eng.config.peer.endpoint,
                )
            }
        }
    }

    // ------------------------------------------------------------------ stop
    /** Releases sockets/fd. Never stops the service itself — connect() reuses it. */
    private fun teardown() {
        active.set(false)
        running = false
        try {
            udp?.close()
        } catch (e: Exception) {
        }
        try {
            tun?.close()
        } catch (e: Exception) {
        }
        udp = null
        tun = null
        engine = null
    }

    private fun disconnect() {
        teardown()
        VpnState.status(VpnState.Status.DISCONNECTED)
        runCatching { stopForegroundCompat() }
        stopSelf()
    }

    override fun onDestroy() {
        teardown()
        VpnState.status(VpnState.Status.DISCONNECTED)
        super.onDestroy()
    }

    // ------------------------------------------------------------------ notif
    private fun startForegroundCompat(session: String) {
        val nm = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                getString(R.string.vpn_channel_name),
                NotificationManager.IMPORTANCE_LOW,
            ).apply { description = getString(R.string.vpn_channel_desc) }
            nm.createNotificationChannel(channel)
        }
        val openApp = PendingIntent.getActivity(
            this, 0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE,
        )
        @Suppress("DEPRECATION")
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            Notification.Builder(this)
        }
        val notification = builder
            .setContentTitle(getString(R.string.app_name))
            .setContentText(getString(R.string.notif_connected) + " · " + session)
            .setSmallIcon(android.R.drawable.ic_lock_lock)
            .setContentIntent(openApp)
            .setOngoing(true)
            .build()
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(
                NOTIFY_ID, notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE,
            )
        } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIFY_ID, notification, 0 /* default type */)
        } else {
            startForeground(NOTIFY_ID, notification)
        }
    }

    private fun stopForegroundCompat() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
            stopForeground(STOP_FOREGROUND_REMOVE)
        } else {
            @Suppress("DEPRECATION")
            stopForeground(true)
        }
    }

    // --------------------------------------------------------------- helpers
    private fun splitAddrPrefix(cidr: String): Pair<String, Int> {
        val idx = cidr.indexOf('/')
        return if (idx < 0) cidr to 32 else
            cidr.substring(0, idx) to (cidr.substring(idx + 1).toIntOrNull() ?: 32)
    }
}
