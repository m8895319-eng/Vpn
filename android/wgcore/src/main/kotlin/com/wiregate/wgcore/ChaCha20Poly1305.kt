package com.wiregate.wgcore

import java.math.BigInteger

/**
 * ChaCha20-Poly1305 AEAD (RFC 8439) — pure Kotlin.
 *
 * Used by WireGuard for handshake messages (nonce 0/1/2) and transport
 * messages (nonce = 4 zero bytes || 64-bit LE counter).
 */
object ChaCha20Poly1305 {
    private const val TAG_SIZE = 16
    private val SIGMA = intArrayOf(
        0x61707865, 0x3320646e, 0x79622d32, 0x6b206574,
    ) // "expand 32-byte k"

    // ---------------------------------------------------------------- chacha20
    private fun rotl(x: Int, n: Int): Int = Integer.rotateLeft(x, n)

    private fun quarterRound(s: IntArray, a: Int, b: Int, c: Int, d: Int) {
        s[a] = s[a] + s[b]; s[d] = rotl(s[d] xor s[a], 16)
        s[c] = s[c] + s[d]; s[b] = rotl(s[b] xor s[c], 12)
        s[a] = s[a] + s[b]; s[d] = rotl(s[d] xor s[a], 8)
        s[c] = s[c] + s[d]; s[b] = rotl(s[b] xor s[c], 7)
    }

    /** ChaCha20 keystream block for the given counter (RFC 8439 §2.3). */
    fun chacha20Block(key: ByteArray, counter: Int, nonce: ByteArray): ByteArray {
        require(key.size == 32 && nonce.size == 12)
        val state = IntArray(16)
        for (i in 0..3) state[i] = SIGMA[i]
        for (i in 0..7) {
            state[4 + i] = (key[i * 4].toInt() and 0xff) or
                ((key[i * 4 + 1].toInt() and 0xff) shl 8) or
                ((key[i * 4 + 2].toInt() and 0xff) shl 16) or
                ((key[i * 4 + 3].toInt() and 0xff) shl 24)
        }
        state[12] = counter
        for (i in 0..2) {
            state[13 + i] = (nonce[i * 4].toInt() and 0xff) or
                ((nonce[i * 4 + 1].toInt() and 0xff) shl 8) or
                ((nonce[i * 4 + 2].toInt() and 0xff) shl 16) or
                ((nonce[i * 4 + 3].toInt() and 0xff) shl 24)
        }
        val w = state.copyOf()
        for (i in 0..9) {
            quarterRound(w, 0, 4, 8, 12)
            quarterRound(w, 1, 5, 9, 13)
            quarterRound(w, 2, 6, 10, 14)
            quarterRound(w, 3, 7, 11, 15)
            quarterRound(w, 0, 5, 10, 15)
            quarterRound(w, 1, 6, 11, 12)
            quarterRound(w, 2, 7, 8, 13)
            quarterRound(w, 3, 4, 9, 14)
        }
        val out = ByteArray(64)
        for (i in 0..15) {
            val v = w[i] + state[i]
            out[i * 4] = v.toByte()
            out[i * 4 + 1] = (v ushr 8).toByte()
            out[i * 4 + 2] = (v ushr 16).toByte()
            out[i * 4 + 3] = (v ushr 24).toByte()
        }
        return out
    }

    /** XOR [data] with the ChaCha20 keystream starting at [counter]. */
    fun chacha20Xor(key: ByteArray, counter: Int, nonce: ByteArray, data: ByteArray): ByteArray {
        val out = ByteArray(data.size)
        var off = 0
        var ctr = counter
        while (off < data.size) {
            val block = chacha20Block(key, ctr, nonce)
            val n = minOf(64, data.size - off)
            for (i in 0 until n) out[off + i] = (data[off + i].toInt() xor block[i].toInt()).toByte()
            off += n
            ctr++
        }
        return out
    }

    // ---------------------------------------------------------------- poly1305
    private val P130 = BigInteger.ONE.shiftLeft(130).subtract(BigInteger.valueOf(5))
    private val MOD128 = BigInteger.ONE.shiftLeft(128)
    private val RFC_CLAMP = BigInteger("0ffffffc0ffffffc0ffffffc0fffffff", 16)

    /** Poly1305 one-time authenticator (RFC 8439 §2.5). */
    fun poly1305Tag(key16: ByteArray, data: ByteArray): ByteArray {
        require(key16.size == 32) { "poly1305 key must be 32 bytes" }
        val r = leBytesToInt(key16.copyOfRange(0, 16)).and(RFC_CLAMP)
        val s = leBytesToInt(key16.copyOfRange(16, 32))
        var a = BigInteger.ZERO
        var off = 0
        while (off < data.size) {
            val n = minOf(16, data.size - off)
            val block = ByteArray(n + 1)
            System.arraycopy(data, off, block, 0, n)
            block[n] = 1 // pad bit
            a = a.add(leBytesToInt(block)).mod(P130)
            a = r.multiply(a).mod(P130)
            off += n
        }
        val tag = a.add(s).mod(MOD128)
        return intToLeBytes(tag, 16)
    }

    // ------------------------------------------------------------------- AEAD
    /**
     * Encrypt and authenticate: returns ciphertext || 16-byte tag.
     * [aad] is the associated data (handshake messages use the running hash).
     */
    fun seal(key: ByteArray, nonce: ByteArray, plaintext: ByteArray, aad: ByteArray): ByteArray {
        require(key.size == 32 && nonce.size == 12)
        val polyKey = chacha20Xor(key, 0, nonce, ByteArray(32))
        val ct = chacha20Xor(key, 1, nonce, plaintext)
        val macData = pad16(aad) + pad16(ct) +
            intToLeBytes(aad.size.toLong(), 8) + intToLeBytes(ct.size.toLong(), 8)
        val tag = poly1305Tag(polyKey, macData)
        return ct + tag
    }

    /** Decrypt and verify; returns plaintext or null on any failure. */
    fun open(key: ByteArray, nonce: ByteArray, sealed: ByteArray, aad: ByteArray): ByteArray? {
        if (sealed.size < TAG_SIZE) return null
        val ct = sealed.copyOfRange(0, sealed.size - TAG_SIZE)
        val tag = sealed.copyOfRange(sealed.size - TAG_SIZE, sealed.size)
        val polyKey = try {
            chacha20Xor(key, 0, nonce, ByteArray(32))
        } catch (e: Exception) {
            return null
        }
        val macData = pad16(aad) + pad16(ct) +
            intToLeBytes(aad.size.toLong(), 8) + intToLeBytes(ct.size.toLong(), 8)
        val expect = poly1305Tag(polyKey, macData)
        // constant-time-ish compare
        var diff = 0
        for (i in 0 until 16) diff = diff or (tag[i].toInt() xor expect[i].toInt())
        if (diff != 0) return null
        return try {
            chacha20Xor(key, 1, nonce, ct)
        } catch (e: Exception) {
            null
        }
    }

    /** WireGuard transport nonce: 4 zero bytes || 64-bit little-endian counter. */
    fun transportNonce(counter: Long): ByteArray {
        val n = ByteArray(12)
        for (i in 0..7) n[4 + i] = ((counter ushr (8 * i)) and 0xFF).toByte()
        return n
    }

    // ------------------------------------------------------------- byte utils
    /** RFC 8439 §2.8: zero-pad to a multiple of 16 bytes. */
    fun pad16(data: ByteArray): ByteArray {
        val r = data.size % 16
        return if (r == 0) data else data + ByteArray(16 - r)
    }

    fun leBytesToInt(bytes: ByteArray): BigInteger = BigInteger(1, bytes.reversedArray())

    fun intToLeBytes(value: BigInteger, size: Int): ByteArray {
        var v = value
        val out = ByteArray(size)
        for (i in 0 until size) {
            out[i] = v.and(BigInteger.valueOf(0xFF)).toInt().toByte()
            v = v.shiftRight(8)
        }
        return out
    }

    fun intToLeBytes(value: Long, size: Int): ByteArray =
        intToLeBytes(BigInteger.valueOf(value), size)
}
