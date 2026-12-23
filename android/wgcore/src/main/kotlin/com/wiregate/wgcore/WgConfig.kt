package com.wiregate.wgcore

/**
 * WireGuard `.conf` parser — standard ini format produced by the control
 * panel (and compatible with official WireGuard clients).
 */
data class WgInterfaceConfig(
    val privateKey: String,
    val address: String,          // e.g. "10.66.0.5/24" (may be comma list)
    val dns: List<String>,
    val mtu: Int,
    val listenPort: Int = 0,
)

data class WgPeerConfig(
    val publicKey: String,
    val presharedKey: String? = null,
    val endpoint: String,         // host:port
    val allowedIps: List<String>,
    val persistentKeepalive: Int = 0,
)

data class WgConfig(
    val iface: WgInterfaceConfig,
    val peer: WgPeerConfig,
) {
    companion object {
        fun parse(text: String): WgConfig {
            var section = ""
            val iface = mutableMapOf<String, String>()
            val peer = mutableMapOf<String, String>()
            for (raw in text.lineSequence()) {
                val line = raw.trim()
                if (line.isEmpty() || line.startsWith("#") || line.startsWith(";")) continue
                when {
                    line.equals("[Interface]", ignoreCase = true) -> section = "interface"
                    line.equals("[Peer]", ignoreCase = true) -> section = "peer"
                    else -> {
                        val idx = line.indexOf('=')
                        if (idx <= 0) continue
                        val k = line.substring(0, idx).trim().lowercase()
                        val v = line.substring(idx + 1).trim()
                        when (section) {
                            "interface" -> iface[k] = v
                            "peer" -> peer[k] = v
                        }
                    }
                }
            }
            val priv = iface["privatekey"] ?: error("missing Interface.PrivateKey")
            val pub = peer["publickey"] ?: error("missing Peer.PublicKey")
            val address = iface["address"] ?: error("missing Interface.Address")
            val endpoint = peer["endpoint"] ?: error("missing Peer.Endpoint")
            return WgConfig(
                WgInterfaceConfig(
                    privateKey = priv,
                    address = address,
                    dns = (iface["dns"] ?: "").split(",").map { it.trim() }.filter { it.isNotEmpty() },
                    mtu = (iface["mtu"] ?: "1420").toIntOrNull() ?: 1420,
                    listenPort = (iface["listenport"] ?: "0").toIntOrNull() ?: 0,
                ),
                WgPeerConfig(
                    publicKey = pub,
                    presharedKey = peer["presharedkey"],
                    endpoint = endpoint,
                    allowedIps = (peer["allowedips"] ?: "0.0.0.0/0")
                        .split(",").map { it.trim() }.filter { it.isNotEmpty() },
                    persistentKeepalive = (peer["persistentkeepalive"] ?: "0").toIntOrNull() ?: 0,
                ),
            )
        }

        fun decodeKey(b64: String): ByteArray = java.util.Base64.getDecoder().decode(b64.trim())
    }
}
