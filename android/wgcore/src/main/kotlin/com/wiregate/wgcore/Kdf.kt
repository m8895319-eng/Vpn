package com.wiregate.wgcore

/**
 * WireGuard key derivation: HMAC-BLAKE2s-256 based HKDF variant
 * (see wireguard-go device/noise-helpers.go — KDF1/KDF2/KDF3).
 *
 * HMAC uses BLAKE2s-256 as the inner/outer hash with a 64-byte block size.
 */
object Kdf {
    /** HMAC-BLAKE2s-256 (RFC 2104 construction with BLAKE2s-256, block=64). */
    fun hmac(key: ByteArray, vararg messages: ByteArray): ByteArray {
        val blockSize = 64
        var k = key
        if (k.size > blockSize) k = Blake2s.hash(k, 32)
        val keyPad = ByteArray(blockSize)
        System.arraycopy(k, 0, keyPad, 0, k.size)

        val innerPad = ByteArray(blockSize) { (keyPad[it].toInt() xor 0x36).toByte() }
        val outerPad = ByteArray(blockSize) { (keyPad[it].toInt() xor 0x5c).toByte() }

        var inner = innerPad
        for (m in messages) inner += m
        val innerHash = Blake2s.hash(inner, 32)
        return Blake2s.hash(outerPad + innerHash, 32)
    }

    fun kdf1(key: ByteArray, input: ByteArray): ByteArray {
        val t0 = hmac(key, input)
        return hmac(t0, byteArrayOf(0x01))
    }

    fun kdf2(key: ByteArray, input: ByteArray): Pair<ByteArray, ByteArray> {
        val prk = hmac(key, input)
        val t0 = hmac(prk, byteArrayOf(0x01))
        val t1 = hmac(prk, t0, byteArrayOf(0x02))
        return t0 to t1
    }

    fun kdf3(key: ByteArray, input: ByteArray): Triple<ByteArray, ByteArray, ByteArray> {
        val prk = hmac(key, input)
        val t0 = hmac(prk, byteArrayOf(0x01))
        val t1 = hmac(prk, t0, byteArrayOf(0x02))
        val t2 = hmac(prk, t1, byteArrayOf(0x03))
        return Triple(t0, t1, t2)
    }
}
