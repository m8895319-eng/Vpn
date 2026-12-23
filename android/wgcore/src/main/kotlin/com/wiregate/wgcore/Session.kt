package com.wiregate.wgcore

/**
 * Transport session: encrypt/decrypt WireGuard data packets (type 4) with
 * replay protection (sliding window, like wireguard-go replay.Filter).
 */
class Session(
    private val sendKey: ByteArray,
    private val recvKey: ByteArray,
    val localIndex: Int,
    val remoteIndex: Int,
    val createdAtMs: Long = System.currentTimeMillis(),
) {
    private var sendCounter = 0L

    // replay window: bit i set => counter (maxCounter - 1 - i) already seen
    private var maxCounter = -1L
    private var window = 0L // 64-bit sliding window

    /** Seal a plaintext IP packet (or empty payload for keepalive). */
    fun seal(plain: ByteArray): ByteArray {
        val counter = sendCounter
        sendCounter++
        val nonce = ChaCha20Poly1305.transportNonce(counter)
        val ct = ChaCha20Poly1305.seal(sendKey, nonce, plain, ByteArray(0))
        return Messages.u32Le(Messages.TYPE_TRANSPORT) +
            Messages.u32Le(remoteIndex) +
            Messages.u64Le(counter) +
            ct
    }

    /**
     * Open a transport message. Returns the plaintext, or null when the packet
     * is invalid, addressed to another session, replayed, or too old.
     */
    fun open(msg: ByteArray): ByteArray? {
        if (msg.size < 32) return null // 16 header + 16 tag minimum
        if (Messages.readU32Le(msg, 0) != Messages.TYPE_TRANSPORT) return null
        if (Messages.readU32Le(msg, 4) != localIndex) return null
        val counter = Messages.readU64Le(msg, 8)
        if (!validateCounter(counter)) return null
        val nonce = ChaCha20Poly1305.transportNonce(counter)
        val body = msg.copyOfRange(16, msg.size)
        return ChaCha20Poly1305.open(recvKey, nonce, body, ByteArray(0))
    }

    /** WireGuard-style64-bit sliding-window replay filter. */
    private fun validateCounter(counter: Long): Boolean {
        if (counter >= REJECT_AFTER_MESSAGES) return false
        synchronized(this) {
            if (counter > maxCounter) {
                val diff = counter - maxCounter
                window = if (diff >= 64) 0L else (window shl diff.toInt()) or 1L
                maxCounter = counter
                return true
            }
            val diff = (maxCounter - counter).toInt()
            if (diff >= 64) return false
            val mask = 1L shl diff
            if (window and mask != 0L) return false // replay
            window = window or mask
            return true
        }
    }

    companion object {
        const val REJECT_AFTER_MESSAGES = 0x1000000000000000L // 2^60
        const val REKEY_AFTER_MESSAGES = 0x4000000000000000L // 2^62
        const val REKEY_AFTER_TIME_MS = 120_000L // 2 minutes
    }
}
