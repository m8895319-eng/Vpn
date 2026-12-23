package com.wiregate.wgcore

import java.io.BufferedReader
import java.io.BufferedWriter
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.util.Base64
import kotlin.system.exitProcess

/**
 * JVM test harness for the WireGate crypto/protocol core.
 *
 * Part A — differential tests of every primitive against Python oracles
 *          (hashlib/hmac/cryptography), plus protocol round-trip checks.
 * Part B — LIVE handshake + data exchange against the real kernel WireGuard
 *          interface (wg0) in this machine's network namespace.
 *
 * Run via scripts/test-wgcore.sh
 */
object Harness {
    var passed = 0
    var failed = 0

    fun check(name: String, ok: Boolean, detail: String = "") {
        if (ok) {
            passed++
            println("  ok   $name")
        } else {
            failed++
            println("  FAIL $name ${if (detail.isNotEmpty()) "-> $detail" else ""}")
        }
    }

    fun hex(b: ByteArray): String = b.joinToString("") { "%02x".format(it) }
    /** Empty byte fields are encoded as "-" so line-protocol stays unambiguous. */
    fun hx(b: ByteArray): String = if (b.isEmpty()) "-" else hex(b)
    fun unhex(s: String): ByteArray =
        ByteArray(s.length / 2) { s.substring(it * 2, it * 2 + 2).toInt(16).toByte() }

    class Oracle {
        private val proc = ProcessBuilder(
            System.getenv("WIREGATE_PY") ?: "python3",
            System.getenv("WIREGATE_ORACLE") ?: "tools/wg_oracle.py",
        ).redirectErrorStream(false).start()
        private val writer = BufferedWriter(OutputStreamWriter(proc.outputStream))
        private val reader = BufferedReader(InputStreamReader(proc.inputStream))

        fun call(vararg args: String): String {
            writer.write(args.joinToString(" "))
            writer.newLine()
            writer.flush()
            return reader.readLine() ?: "EOF"
        }

        fun close() {
            writer.close()
            proc.destroy()
        }
    }

    var rng = java.util.Random(20261221)

    fun randomBytes(n: Int): ByteArray = ByteArray(n).also { rng.nextBytes(it) }

    // ================================================================ PART A
    fun partA() {
        println("== Part A: differential tests vs Python oracles ==")
        val o = Oracle()
        try {
            // --- BLAKE2s ---
            var blakeOk = true
            repeat(300) {
                val n = rng.nextInt(200)
                val data = randomBytes(n)
                val size = 1 + rng.nextInt(32)
                val keyed = rng.nextBoolean()
                val key = if (keyed) randomBytes(1 + rng.nextInt(32)) else ByteArray(0)
                val expect = o.call("BLAKE2", hx(data), size.toString(), hx(key))
                val got = hex(Blake2s.hash(data, size, key))
                if (expect != got) {
                    blakeOk = false
                    println("    blake mismatch size=$size keyed=$keyed n=$n exp=$expect got=$got")
                    return@repeat
                }
                passed++
            }
            check("blake2s x300 (digest 1..32, keyed/unkeyed)", blakeOk)

            // --- X25519 ---
            var xOk = true
            repeat(50) {
                val s1 = randomBytes(32)
                val s2 = randomBytes(32)
                val p2 = X25519.publicKey(s2)
                val expect = o.call("X25519", hx(s1), hx(p2))
                val got = hex(X25519.dh(s1, p2) ?: ByteArray(0))
                if (expect != got) {
                    xOk = false
                    println("    x25519 mismatch exp=$expect got=$got")
                    return@repeat
                }
                // public key derivation
                val pubExpect = o.call("PUBKEY", hx(s1))
                if (pubExpect != hex(X25519.publicKey(s1))) xOk = false
                passed++
            }
            check("x25519 dh + pubkey x50", xOk)

            // --- ChaCha20-Poly1305 AEAD ---
            var aeadOk = true
            repeat(50) {
                val key = randomBytes(32)
                val nonce = randomBytes(12)
                val aad = randomBytes(rng.nextInt(40))
                val pt = randomBytes(rng.nextInt(300))
                val expect = o.call("AEADSEAL", hx(key), hx(nonce), hx(aad), hx(pt))
                val sealed = ChaCha20Poly1305.seal(key, nonce, pt, aad)
                if (expect != hex(sealed)) {
                    aeadOk = false
                    println("    aead seal mismatch")
                    return@repeat
                }
                val opened = ChaCha20Poly1305.open(key, nonce, sealed, aad)
                if (opened == null || !opened.contentEquals(pt)) aeadOk = false
                // tampered tag must fail
                val bad = sealed.copyOf().also { it[it.size - 1] = (it[it.size - 1].toInt() xor 1).toByte() }
                if (ChaCha20Poly1305.open(key, nonce, bad, aad) != null) aeadOk = false
                passed++
            }
            check("chacha20-poly1305 seal/open/tamper x50", aeadOk)

            // --- HMAC + KDF ---
            var kdfOk = true
            repeat(50) {
                val key = randomBytes(32)
                val msg = randomBytes(rng.nextInt(100))
                if (o.call("HMAC", hx(key), hx(msg)) != hex(Kdf.hmac(key, msg))) kdfOk = false
                val e1 = o.call("KDF1", hx(key), hx(msg))
                if (e1 != hex(Kdf.kdf1(key, msg))) kdfOk = false
                val e2 = o.call("KDF2", hx(key), hx(msg)).split(",")
                val g2 = Kdf.kdf2(key, msg)
                if (e2[0] != hex(g2.first) || e2[1] != hex(g2.second)) kdfOk = false
                val e3 = o.call("KDF3", hx(key), hx(msg)).split(",")
                val g3 = Kdf.kdf3(key, msg)
                if (e3[0] != hex(g3.first) || e3[1] != hex(g3.second) || e3[2] != hex(g3.third)) kdfOk = false
                passed++
            }
            check("hmac-blake2s + kdf1/2/3 x50", kdfOk)

            // --- message framing sizes ---
            check("initiation size == 148", Messages.INITIATION_SIZE == 148)
            check("response size == 92", Messages.RESPONSE_SIZE == 92)

            // --- config parser round-trip ---
            val conf = """
                [Interface]
                PrivateKey = ${Base64.getEncoder().encodeToString(randomBytes(32))}
                Address = 10.66.0.7/24
                DNS = 1.1.1.1, 9.9.9.9
                MTU = 1420

                [Peer]
                PublicKey = ${Base64.getEncoder().encodeToString(randomBytes(32))}
                Endpoint = vpn.example.com:51820
                AllowedIPs = 0.0.0.0/0, ::/0
                PersistentKeepalive = 25
            """.trimIndent()
            val parsed = WgConfig.parse(conf)
            check("config parser", parsed.iface.mtu == 1420 &&
                parsed.peer.endpoint == "vpn.example.com:51820" &&
                parsed.iface.dns.size == 2 && parsed.peer.allowedIps.size == 2)
        } finally {
            o.close()
        }
    }

    // ================================================================ PART B
    fun sh(vararg cmd: String): String {
        val p = ProcessBuilder(*cmd).redirectErrorStream(true).start()
        val out = p.inputStream.readBytes().toString(Charsets.UTF_8)
        p.waitFor()
        return out.trim()
    }

    fun sudoSh(vararg cmd: String): String {
        val full = if (System.getenv("USER") == "root") arrayOf(*cmd)
        else arrayOf("sudo", "-n", *cmd)
        return sh(*full)
    }

    fun icmpEchoRequest(src: String, dst: String, payload: ByteArray, id: Int, seq: Int): ByteArray {
        fun ip4(s: String): ByteArray = s.split(".").map { it.toInt().toByte() }.toByteArray()
        val icmpLen = 8 + payload.size
        val totalLen = 20 + icmpLen
        val hdr = ByteArray(20)
        hdr[0] = 0x45
        hdr[2] = ((totalLen shr 8) and 0xFF).toByte()
        hdr[3] = (totalLen and 0xFF).toByte()
        hdr[4] = 0x12; hdr[5] = 0x34
        hdr[8] = 64
        hdr[9] = 1 // ICMP
        System.arraycopy(ip4(src), 0, hdr, 12, 4)
        System.arraycopy(ip4(dst), 0, hdr, 16, 4)
        val csum = checksum(hdr)
        hdr[10] = (csum shr 8).toByte(); hdr[11] = csum.toByte()

        val icmp = ByteArray(icmpLen)
        icmp[0] = 8 // echo request
        icmp[4] = (id shr 8).toByte(); icmp[5] = id.toByte()
        icmp[6] = (seq shr 8).toByte(); icmp[7] = seq.toByte()
        System.arraycopy(payload, 0, icmp, 8, payload.size)
        val icsum = checksum(icmp)
        icmp[2] = (icsum shr 8).toByte(); icmp[3] = icsum.toByte()
        return hdr + icmp
    }

    fun checksum(data: ByteArray): Int {
        var sum = 0L
        var i = 0
        while (i + 1 < data.size) {
            sum += ((data[i].toInt() and 0xFF) shl 8) or (data[i + 1].toInt() and 0xFF)
            i += 2
        }
        if (i < data.size) sum += (data[i].toInt() and 0xFF) shl 8
        while (sum ushr 16 != 0L) sum = (sum and 0xFFFF) + (sum ushr 16)
        return sum.inv().toInt() and 0xFFFF
    }

    fun partB() {
        println("== Part B: LIVE handshake against kernel WireGuard (wg0) ==")
        val iface = System.getenv("WG_INTERFACE") ?: "wg0"
        val ourIp = "10.66.0.200"
        val serverIp = "10.66.0.1"

        // server public key + endpoint port
        val serverPub = sudoSh("wg", "show", iface, "public-key")
        check("read server public key", serverPub.contains("="), serverPub)
        val port = (System.getenv("WG_PORT") ?: "51820").toInt()

        // keys for the test client
        val priv = randomBytes(32)
        val pub = X25519.publicKey(priv)
        val privB64 = Base64.getEncoder().encodeToString(priv)
        val pubB64 = Base64.getEncoder().encodeToString(pub)

        val conf = """
            [Interface]
            PrivateKey = $privB64
            Address = $ourIp/24
            MTU = 1420

            [Peer]
            PublicKey = $serverPub
            Endpoint = 127.0.0.1:$port
            AllowedIPs = 0.0.0.0/0, ::/0
            PersistentKeepalive = 25
        """.trimIndent()

        val engine = WireGuardEngine(conf)
        check("engine built from .conf", engine.localPublic.contentEquals(pub))

        // register peer on the real server
        sudoSh("wg", "set", iface, "peer", pubB64, "allowed-ips", "$ourIp/32")
        try {
            val sock = DatagramSocket()
            sock.soTimeout = 4000
            val serverAddr = InetAddress.getByName("127.0.0.1")

            fun send(bytes: ByteArray) {
                sock.send(DatagramPacket(bytes, bytes.size, serverAddr, port))
            }

            fun recv(timeoutMs: Int = 4000): ByteArray? {
                sock.soTimeout = timeoutMs
                return try {
                    val buf = ByteArray(2048)
                    val p = DatagramPacket(buf, buf.size)
                    sock.receive(p)
                    buf.copyOf(p.length)
                } catch (e: java.net.SocketTimeoutException) {
                    null
                }
            }

            fun drain() {
                while (recv(300) != null) { /* discard */ }
            }

            // --- handshake ---
            val init = engine.createInitiation()
            check("initiation is 148 bytes", init.size == 148, "got ${init.size}")
            send(init)
            val resp = recv()
            check("received handshake response", resp != null && resp.size == 92,
                "got ${resp?.size ?: "timeout"}")
            val hs = engine.handleDatagram(resp!!)
            check("handshake accepted", hs.kind == WireGuardEngine.InputKind.HANDSHAKE_COMPLETE)
            check("session established", engine.isEstablished())

            val hsLine = sudoSh("wg", "show", iface, "latest-handshakes")
            check("server recorded handshake", hsLine.contains(pubB64.trim()))

            // --- ICMP echo through the tunnel ---
            val payload = "wiregate-live-tunnel-test-42".toByteArray()
            val req = icmpEchoRequest(ourIp, serverIp, payload, 0xBEEF, 1)
            val wrapped = engine.wrapPacket(req)
            check("packet encrypted", wrapped != null && wrapped.size == req.size + 32)
            send(wrapped!!)

            val reply1 = recv()
            check("received reply datagram", reply1 != null)
            val inp = engine.handleDatagram(reply1!!)
            check("reply decrypted to DATA", inp.kind == WireGuardEngine.InputKind.DATA)
            val pkt = inp.packet!!
            check("IPv4 reply", pkt.size >= 28 && (pkt[0].toInt() and 0xF0) == 0x40)
            check("ICMP echo reply type=0", pkt[20] == 0.toByte())
            val gotPayload = pkt.copyOfRange(28, pkt.size)
            val payloadOk = gotPayload.take(payload.size).toByteArray().contentEquals(payload) &&
                gotPayload.drop(payload.size).all { it == 0.toByte() }
            check("payload intact through tunnel", payloadOk,
                "pktLen=${pkt.size} ipLen=${((pkt[2].toInt() and 0xFF) shl 8) or (pkt[3].toInt() and 0xFF)} hex=${hex(pkt)}")
            val src = (12..15).map { pkt[it].toInt() and 0xFF }
            val dst = (16..19).map { pkt[it].toInt() and 0xFF }
            // reply: source = VPN server, destination = client
            check("src/dst swapped", src == listOf(10, 66, 0, 1) &&
                dst == listOf(10, 66, 0, 200), "src=$src dst=$dst")

            // --- transfer counters increased on the server ---
            val transfer = sudoSh("wg", "show", iface, "transfer")
            val line = transfer.lineSequence().firstOrNull { it.startsWith(pubB64.trim()) }
            val fields = line?.split("\t") ?: emptyList()
            val bytesMoved = if (fields.size >= 3) {
                (fields[1].toLongOrNull() ?: 0) + (fields[2].toLongOrNull() ?: 0)
            } else 0L
            check("server sees traffic (rx+tx > 0)", bytesMoved > 0, transfer)

            // --- keepalive (empty transport) ---
            val ka = engine.keepalive()
            check("keepalive built", ka != null && ka.size == 32)
            send(ka!!)

            // --- tampered packet must be rejected (server stays silent) ---
            drain()
            val req2 = icmpEchoRequest(ourIp, serverIp, payload, 0xBEEF, 2)
            val sealed2 = engine.wrapPacket(req2)!!
            val tampered = sealed2.copyOf().also { it[20] = (it[20].toInt() xor 0x01).toByte() }
            send(tampered)
            val afterTamper = recv()
            if (afterTamper != null) {
                val r = engine.handleDatagram(afterTamper)
                check("tampered packet rejected", r.kind == WireGuardEngine.InputKind.IGNORED,
                    r.kind.name)
            } else {
                check("tampered packet rejected (server silent)", true)
            }

            // --- replay of a captured INBOUND packet must be rejected ---
            val replay = engine.handleDatagram(reply1)
            check("replayed inbound packet rejected",
                replay.kind == WireGuardEngine.InputKind.IGNORED)

            // --- re-handshake (rekey) while session is live ---
            drain()
            Thread.sleep(1200) // kernel rate-limits initiations to ~1/sec
            val init2 = engine.createInitiation()
            send(init2)
            val resp2 = recv()
            check("rekey response received", resp2 != null)
            check("rekey accepted", engine.handleDatagram(resp2!!).kind ==
                WireGuardEngine.InputKind.HANDSHAKE_COMPLETE)
            val req3 = icmpEchoRequest(ourIp, serverIp, payload, 0xBEEF, 3)
            send(engine.wrapPacket(req3)!!)
            val reply3 = recv()
            check("data flows after rekey", reply3 != null &&
                engine.handleDatagram(reply3!!).kind == WireGuardEngine.InputKind.DATA)

            sock.close()
        } finally {
            sudoSh("wg", "set", iface, "peer", pubB64, "remove")
        }
    }

    fun main(args: Array<String>) {
        val mode = args.firstOrNull() ?: "all"
        if (mode == "all" || mode == "a") partA()
        if (mode == "all" || mode == "b") partB()
        println("RESULT: $passed passed, $failed failed")
        if (failed > 0) exitProcess(1)
    }
}

fun main(args: Array<String>) = Harness.main(args)
