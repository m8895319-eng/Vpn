package com.wiregate.wgcore

import java.math.BigInteger

/**
 * X25519 Diffie-Hellman (RFC 7748) — pure Kotlin Montgomery ladder.
 *
 * All WireGuard keys are 32-byte little-endian values.
 */
object X25519 {
    private val P: BigInteger = BigInteger.valueOf(2).pow(255).subtract(BigInteger.valueOf(19))
    private val A24: BigInteger = BigInteger.valueOf(121665)
    private val ONE: BigInteger = BigInteger.ONE
    private val ZERO: BigInteger = BigInteger.ZERO

    private fun decodeLe(bytes: ByteArray): BigInteger =
        BigInteger(1, bytes.reversedArray())

    private fun encodeLe(n: BigInteger): ByteArray {
        var v = n.mod(P)
        var bytes = v.toByteArray() // big-endian, may have sign byte
        // strip leading sign zero
        if (bytes.isNotEmpty() && bytes[0] == 0.toByte()) bytes = bytes.copyOfRange(1, bytes.size)
        if (bytes.size > 32) bytes = bytes.copyOfRange(bytes.size - 32, bytes.size)
        val out = ByteArray(32)
        // reverse into little-endian
        for (i in bytes.indices) out[i] = bytes[bytes.size - 1 - i]
        return out
    }

    /** Clamp a 32-byte scalar per RFC 7748 §5. */
    fun clamp(scalar: ByteArray): ByteArray {
        require(scalar.size == 32)
        val s = scalar.copyOf()
        s[0] = (s[0].toInt() and 248).toByte()
        s[31] = (((s[31].toInt() and 127) or 64)).toByte()
        return s
    }

    /** Montgomery ladder: returns X25519(k, u). */
    fun x25519(k: ByteArray, u: ByteArray): ByteArray {
        require(k.size == 32 && u.size == 32)
        val kk = decodeLe(clamp(k))
        var x1 = decodeLe(u).mod(P)
        var x2 = ONE
        var z2 = ZERO
        var x3 = x1
        var z3 = ONE
        var swap = 0

        for (t in 254 downTo 0) {
            val kt = (kk.shiftRight(t) and ONE).toInt().toInt()
            swap = swap xor kt
            if (swap == 1) {
                var tmp = x2; x2 = x3; x3 = tmp
                tmp = z2; z2 = z3; z3 = tmp
            }
            swap = kt

            val a = x2.add(z2).mod(P)
            val aa = a.multiply(a).mod(P)
            val b = x2.subtract(z2).mod(P)
            val bb = b.multiply(b).mod(P)
            val e = aa.subtract(bb).mod(P)
            val c = x3.add(z3).mod(P)
            val d = x3.subtract(z3).mod(P)
            val da = d.multiply(a).mod(P)
            val cb = c.multiply(b).mod(P)
            val daPcb = da.add(cb).mod(P)
            val daMcb = da.subtract(cb).mod(P)
            x3 = daPcb.multiply(daPcb).mod(P)
            z3 = x1.multiply(daMcb.multiply(daMcb).mod(P)).mod(P)
            x2 = aa.multiply(bb).mod(P)
            z2 = e.multiply(aa.add(A24.multiply(e).mod(P)).mod(P)).mod(P)
        }
        if (swap == 1) {
            val tmp = x2; x2 = x3; x3 = tmp
            val tmp2 = z2; z2 = z3; z3 = tmp2
        }
        // x2 * z2^(p-2) mod p  (modular inverse)
        val zInv = z2.modPow(P.subtract(BigInteger.valueOf(2)), P)
        return encodeLe(x2.multiply(zInv).mod(P))
    }

    /** Public key from a (clamped) 32-byte private key. */
    fun publicKey(privateKey: ByteArray): ByteArray =
        x25519(privateKey, ByteArray(32).also { it[0] = 9 }) // base point u=9

    /**
     * Shared secret DH(scalar, peerPublic). Returns null when the result is all
     * zeros (invalid public key — WireGuard rejects these).
     */
    fun dh(privateKey: ByteArray, peerPublic: ByteArray): ByteArray? {
        val ss = x25519(privateKey, peerPublic)
        if (ss.all { it == 0.toByte() }) return null
        return ss
    }
}
