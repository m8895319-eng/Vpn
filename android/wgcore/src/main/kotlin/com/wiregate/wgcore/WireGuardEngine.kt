package com.wiregate.wgcore

/**
 * High-level WireGuard client engine.
 *
 * Transport-agnostic: feed it datagrams you receive off the UDP socket and it
 * returns what to do; hand it IP packets from the TUN device and it returns
 * datagrams to send. Used by the Android VpnService and by the JVM test
 * harness — one code path, fully tested off-device.
 */
class WireGuardEngine(configText: String) {
    val config: WgConfig = WgConfig.parse(configText)

    val localPrivate: ByteArray = WgConfig.decodeKey(config.iface.privateKey)
    val localPublic: ByteArray = X25519.publicKey(localPrivate)
    val remotePublic: ByteArray = WgConfig.decodeKey(config.peer.publicKey)

    private var handshake = newHandshake()
    @Volatile var session: Session? = null
        private set

    @Volatile var lastHandshakeMs: Long = 0
        private set
    @Volatile var txBytes: Long = 0
        private set
    @Volatile var rxBytes: Long = 0
        private set

    private val endpointHost: String
    private val endpointPort: Int

    init {
        val ep = config.peer.endpoint
        val idx = ep.lastIndexOf(':')
        require(idx > 0) { "bad endpoint: $ep" }
        endpointHost = ep.substring(0, idx)
        endpointPort = ep.substring(idx + 1).toInt()
    }

    private fun newHandshake() = InitiatorHandshake(
        localStaticPrivate = localPrivate,
        localStaticPublic = localPublic,
        remoteStaticPublic = remotePublic,
        presharedKey = config.peer.presharedKey?.let { WgConfig.decodeKey(it) } ?: Messages.ZERO32,
    )

    val endpoint: String get() = endpointHost
    val endpointPortInt: Int get() = endpointPort
    val keepaliveSeconds: Int get() = config.peer.persistentKeepalive
    val mtu: Int get() = config.iface.mtu

    /** True when we need (another) handshake. */
    fun needsHandshake(): Boolean {
        val s = session ?: return true
        if (System.currentTimeMillis() - s.createdAtMs > Session.REKEY_AFTER_TIME_MS) return true
        if (handshake.state == InitiatorHandshake.STATE_INITIATION_CREATED &&
            System.currentTimeMillis() - lastInitiationMs > 5_000
        ) {
            return true // initiation timed out, retry with a fresh one
        }
        return false
    }

    private var lastInitiationMs = 0L

    /** Build a fresh handshake initiation datagram (also used for retries). */
    fun createInitiation(): ByteArray {
        handshake = newHandshake()
        lastInitiationMs = System.currentTimeMillis()
        return handshake.createInitiation()
    }

    enum class InputKind { IGNORED, HANDSHAKE_COMPLETE, DATA, COOKIE }

    data class Input(val kind: InputKind, val packet: ByteArray? = null)

    /** Process one datagram received from the WireGuard endpoint. */
    fun handleDatagram(data: ByteArray): Input {
        if (data.size < 4) return Input(InputKind.IGNORED)
        return when (Messages.readU32Le(data, 0)) {
            Messages.TYPE_RESPONSE -> {
                if (handshake.consumeResponse(data)) {
                    val s = handshake.beginSession()
                    session = s
                    lastHandshakeMs = System.currentTimeMillis()
                    Input(InputKind.HANDSHAKE_COMPLETE)
                } else {
                    Input(InputKind.IGNORED)
                }
            }
            Messages.TYPE_TRANSPORT -> {
                val s = session
                if (s == null) {
                    Input(InputKind.IGNORED)
                } else {
                    val plain = s.open(data)
                    if (plain == null) Input(InputKind.IGNORED)
                    else {
                        rxBytes += plain.size
                        Input(InputKind.DATA, plain)
                    }
                }
            }
            Messages.TYPE_COOKIE -> Input(InputKind.COOKIE) // rate-limit reply; retry later
            else -> Input(InputKind.IGNORED)
        }
    }

    /**
     * Encrypt an IP packet from the TUN device. Returns null when there is no
     * live session (caller should trigger a handshake and drop the packet —
     * the sending application will retry).
     */
    fun wrapPacket(ipPacket: ByteArray): ByteArray? {
        val s = session ?: return null
        if (System.currentTimeMillis() - s.createdAtMs > Session.REKEY_AFTER_MESSAGES) return null
        val out = s.seal(ipPacket)
        txBytes += ipPacket.size
        return out
    }

    /** Empty transport message = keepalive. */
    fun keepalive(): ByteArray? {
        val s = session ?: return null
        return s.seal(ByteArray(0))
    }

    fun isEstablished(): Boolean = session != null
}
