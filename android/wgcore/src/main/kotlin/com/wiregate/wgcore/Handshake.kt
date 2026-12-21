package com.wiregate.wgcore

import java.security.SecureRandom

/**
 * WireGuard message framing and the Noise_IK initiator handshake.
 *
 * Message layouts (little-endian), ported from wireguard-go
 * device/noise-protocol.go:
 *   initiation : type(4)=1 sender(4) eph(32) static(48) ts(28) mac1(16) mac2(16) = 148
 *   response  : type(4)=2 sender(4) receiver(4) eph(32) empty(16) mac1(16) mac2(16) = 92
 *   transport : type(4)=4 receiver(4) counter(8) ciphertext(+16 tag)
 */
object Messages {
    const val TYPE_INITIATION = 1
    const val TYPE_RESPONSE = 2
    const val TYPE_COOKIE = 3
    const val TYPE_TRANSPORT = 4

    const val INITIATION_SIZE = 148
    const val RESPONSE_SIZE = 92

    const val NOISE_CONSTRUCTION = "Noise_IKpsk2_25519_ChaChaPoly_BLAKE2s"
    const val WG_IDENTIFIER = "WireGuard v1 zx2c4 Jason@zx2c4.com"
    const val WG_LABEL_MAC1 = "mac1----"

    val ZERO32 = ByteArray(32)

    val random = SecureRandom()

    fun randomIndex(): Int {
        // avoid index 0 (reserved)
        var v: Int
        do {
            v = random.nextInt()
        } while (v == 0)
        return v
    }

    fun u32Le(v: Int): ByteArray = byteArrayOf(
        (v and 0xFF).toByte(), ((v ushr 8) and 0xFF).toByte(),
        ((v ushr 16) and 0xFF).toByte(), ((v ushr 24) and 0xFF).toByte(),
    )

    fun readU32Le(b: ByteArray, off: Int): Int =
        (b[off].toInt() and 0xFF) or
            ((b[off + 1].toInt() and 0xFF) shl 8) or
            ((b[off + 2].toInt() and 0xFF) shl 16) or
            ((b[off + 3].toInt() and 0xFF) shl 24)

    fun readU64Le(b: ByteArray, off: Int): Long {
        var v = 0L
        for (i in 7 downTo 0) v = (v shl 8) or (b[off + i].toInt().toLong() and 0xFF)
        return v
    }

    fun u64Le(v: Long): ByteArray {
        val out = ByteArray(8)
        for (i in 0..7) out[i] = ((v ushr (8 * i)) and 0xFF).toByte()
        return out
    }

    /** Precomputed initial chain key / hash (wireguard-go init()). */
    fun initialChainKey(): ByteArray = Blake2s.hash(NOISE_CONSTRUCTION.toByteArray(Charsets.US_ASCII), 32)

    fun initialHash(): ByteArray {
        val ck = initialChainKey()
        return Blake2s.hash(ck + WG_IDENTIFIER.toByteArray(Charsets.US_ASCII), 32)
    }

    /** mac1 key = BLAKE2s-256("mac1----" || responder_static_public). */
    fun mac1Key(responderStaticPublic: ByteArray): ByteArray =
        Blake2s.hash(WG_LABEL_MAC1.toByteArray(Charsets.US_ASCII) + responderStaticPublic, 32)

    /** mac1 = keyed BLAKE2s-128 over the message minus the trailing 32 MAC bytes. */
    fun computeMac1(key: ByteArray, msgWithoutMacs: ByteArray): ByteArray =
        Blake2s.hash(msgWithoutMacs, 16, key)
}

/** Stateful Noise_IK initiator (client side only — what an app needs). */
class InitiatorHandshake(
    private val localStaticPrivate: ByteArray,
    val localStaticPublic: ByteArray,
    val remoteStaticPublic: ByteArray,
    private val presharedKey: ByteArray = Messages.ZERO32,
) {
    var hash: ByteArray = Messages.initialHash()
        private set
    var chainKey: ByteArray = Messages.initialChainKey()
        private set
    var localIndex: Int = 0
        private set
    var remoteIndex: Int = 0
        private set
    var localEphemeralPrivate: ByteArray = Messages.ZERO32
        private set
    var state: Int = STATE_ZEROED
        private set

    private var remoteEphemeral: ByteArray = Messages.ZERO32

    companion object {
        const val STATE_ZEROED = 0
        const val STATE_INITIATION_CREATED = 1
        const val STATE_RESPONSE_CONSUMED = 2
    }

    private fun mixHash(data: ByteArray) {
        hash = Blake2s.hash(hash + data, 32)
    }

    private fun mixKey(input: ByteArray) {
        chainKey = Kdf.kdf1(chainKey, input)
    }

    /** Build a 148-byte handshake initiation message. */
    fun createInitiation(): ByteArray {
        hash = Messages.initialHash()
        chainKey = Messages.initialChainKey()
        state = STATE_ZEROED

        // h = HASH(h, responder static public)
        mixHash(remoteStaticPublic)

        // ephemeral keypair
        localEphemeralPrivate = ByteArray(32).also { Messages.random.nextBytes(it) }
        val ephPub = X25519.publicKey(localEphemeralPrivate)
        mixKey(ephPub)
        mixHash(ephPub)

        // encrypt static public key: AEAD_k(DH(e, rs), 0, s.pub, h)
        var ss = X25519.dh(localEphemeralPrivate, remoteStaticPublic)
            ?: throw IllegalStateException("invalid remote public key")
        var key: ByteArray
        val kdf = Kdf.kdf2(chainKey, ss)
        chainKey = kdf.first; key = kdf.second
        val staticCt = ChaCha20Poly1305.seal(key, ByteArray(12), localStaticPublic, hash)
        mixHash(staticCt)

        // encrypt timestamp: AEAD_k(DH(s, rs), 1, tai64n, h)
        ss = X25519.dh(localStaticPrivate, remoteStaticPublic)
            ?: throw IllegalStateException("invalid remote public key")
        val kdf2 = Kdf.kdf2(chainKey, ss)
        chainKey = kdf2.first; key = kdf2.second
        // NOTE: wireguard-go uses ZeroNonce for the timestamp as well — the
        // static and timestamp messages use *different keys* derived from KDF2.
        val ts = Tai64n.now()
        val tsCt = ChaCha20Poly1305.seal(key, ByteArray(12), ts, hash)

        localIndex = Messages.randomIndex()
        val body = Messages.u32Le(Messages.TYPE_INITIATION) +
            Messages.u32Le(localIndex) +
            ephPub + staticCt + tsCt
        mixHash(tsCt)
        state = STATE_INITIATION_CREATED

        // mac1 (mac2 = zeros)
        val mac1 = Messages.computeMac1(Messages.mac1Key(remoteStaticPublic), body)
        return body + mac1 + ByteArray(16)
    }

    /** Consume a 92-byte handshake response; returns true on success. */
    fun consumeResponse(msg: ByteArray): Boolean {
        if (state != STATE_INITIATION_CREATED) return false
        if (msg.size != Messages.RESPONSE_SIZE) return false
        if (Messages.readU32Le(msg, 0) != Messages.TYPE_RESPONSE) return false
        val sender = Messages.readU32Le(msg, 4)
        val receiver = Messages.readU32Le(msg, 8)
        if (receiver != localIndex) return false
        val ephRemote = msg.copyOfRange(12, 44)
        val emptyCt = msg.copyOfRange(44, 60)

        // finish 3-way DH
        var h = hash
        var ck = chainKey
        h = Blake2s.hash(h + ephRemote, 32)
        ck = Kdf.kdf1(ck, ephRemote)

        var ss = X25519.dh(localEphemeralPrivate, ephRemote) ?: return false
        ck = Kdf.kdf1(ck, ss)

        ss = X25519.dh(localStaticPrivate, ephRemote) ?: return false
        ck = Kdf.kdf1(ck, ss)

        // preshared key (zero unless configured)
        val kdf3 = Kdf.kdf3(ck, presharedKey)
        ck = kdf3.first
        val tau = kdf3.second
        val key = kdf3.third
        h = Blake2s.hash(h + tau, 32)

        // authenticate empty transcript
        val opened = ChaCha20Poly1305.open(key, ByteArray(12), emptyCt, h) ?: return false
        if (opened.isNotEmpty()) return false
        h = Blake2s.hash(h + emptyCt, 32)

        hash = h
        chainKey = ck
        remoteIndex = sender
        remoteEphemeral = ephRemote
        state = STATE_RESPONSE_CONSUMED
        return true
    }

    // (nonce helper retained for API compatibility; WireGuard handshake AEAD
    //  always uses the zero nonce with per-message derived keys)

    /** Derive transport keypair after a successful response (initiator order). */
    fun beginSession(): Session {
        check(state == STATE_RESPONSE_CONSUMED) { "handshake not complete" }
        val (sendKey, recvKey) = Kdf.kdf2(chainKey, ByteArray(0))
        state = STATE_ZEROED
        return Session(sendKey, recvKey, localIndex, remoteIndex)
    }

    private fun nonce(n: Int): ByteArray {
        val out = ByteArray(12)
        out[0] = n.toByte()
        return out
    }
}
