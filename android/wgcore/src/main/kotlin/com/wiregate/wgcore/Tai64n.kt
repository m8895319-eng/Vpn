package com.wiregate.wgcore

/**
 * TAI64N timestamp (12 bytes) as used by WireGuard handshake initiations.
 * Port of wireguard-go tai64n package:
 *   secs  = 0x400000000000000a + unix_seconds   (big-endian)
 *   nanos = nanoseconds & ~0xFFFFFF             (big-endian)
 */
object Tai64n {
    const val SIZE = 12
    private const val BASE = 0x400000000000000aL
    private const val WHITENER_MASK = 0xFFFFFF

    fun now(): ByteArray {
        val ms = System.currentTimeMillis()
        return stamp(ms / 1000, ((ms % 1000).toInt()) * 1_000_000)
    }

    fun stamp(unixSeconds: Long, nanos: Int): ByteArray {
        val out = ByteArray(SIZE)
        val secs = BASE + unixSeconds
        for (i in 0..7) out[i] = ((secs ushr (56 - 8 * i)) and 0xFF).toByte()
        val nano = nanos and WHITENER_MASK.inv()
        for (i in 0..3) out[8 + i] = ((nano ushr (24 - 8 * i)) and 0xFF).toByte()
        return out
    }
}
