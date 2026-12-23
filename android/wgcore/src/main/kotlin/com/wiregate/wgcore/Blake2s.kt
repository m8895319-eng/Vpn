package com.wiregate.wgcore

/**
 * BLAKE2s (RFC 7693) — pure Kotlin implementation.
 *
 * Supports digest sizes 1..32 and optional secret key (as used by WireGuard
 * for keyed MAC1 construction). Block size is 64 bytes (HMAC-BLAKE2s).
 */
object Blake2s {
    private val IV = intArrayOf(
        0x6A09E667.toInt(), 0xBB67AE85.toInt(), 0x3C6EF372.toInt(), 0xA54FF53A.toInt(),
        0x510E527F.toInt(), 0x9B05688C.toInt(), 0x1F83D9AB.toInt(), 0x5BE0CD19.toInt(),
    )

    private val SIGMA = arrayOf(
        intArrayOf(0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15),
        intArrayOf(14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3),
        intArrayOf(11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4),
        intArrayOf(7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8),
        intArrayOf(9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13),
        intArrayOf(2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9),
        intArrayOf(12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11),
        intArrayOf(13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10),
        intArrayOf(6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5),
        intArrayOf(10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0),
    )

    fun hash(input: ByteArray, digestSize: Int = 32, key: ByteArray = ByteArray(0)): ByteArray {
        require(digestSize in 1..32) { "digest size must be 1..32" }
        require(key.size <= 32) { "key must be <= 32 bytes" }

        val h = IntArray(8)
        for (i in 0..7) h[i] = IV[i]
        // parameter block: digest_length | key_length | fanout=1 | depth=1
        h[0] = h[0] xor 0x01010000 xor (key.size shl 8) xor digestSize

        var t = 0L // bytes compressed so far
        val buf = ByteArray(128)
        var bufLen = 0

        fun compress(block: ByteArray, last: Boolean) {
            val m = IntArray(16)
            for (i in 0..15) {
                m[i] = (block[i * 4].toInt() and 0xff) or
                    ((block[i * 4 + 1].toInt() and 0xff) shl 8) or
                    ((block[i * 4 + 2].toInt() and 0xff) shl 16) or
                    ((block[i * 4 + 3].toInt() and 0xff) shl 24)
            }
            val v = IntArray(16)
            for (i in 0..7) {
                v[i] = h[i]
                v[i + 8] = IV[i]
            }
            v[12] = v[12] xor (t and 0xFFFFFFFFL).toInt()
            v[13] = v[13] xor (t ushr 32).toInt()
            if (last) v[14] = v[14] xor -1 // 0xFFFFFFFF
            for (r in 0..9) {
                val s = SIGMA[r]
                g(v, 0, 4, 8, 12, m[s[0]], m[s[1]])
                g(v, 1, 5, 9, 13, m[s[2]], m[s[3]])
                g(v, 2, 6, 10, 14, m[s[4]], m[s[5]])
                g(v, 3, 7, 11, 15, m[s[6]], m[s[7]])
                g(v, 0, 5, 10, 15, m[s[8]], m[s[9]])
                g(v, 1, 6, 11, 12, m[s[10]], m[s[11]])
                g(v, 2, 7, 8, 13, m[s[12]], m[s[13]])
                g(v, 3, 4, 9, 14, m[s[14]], m[s[15]])
            }
            for (i in 0..7) h[i] = h[i] xor v[i] xor v[i + 8]
        }

        fun absorb(data: ByteArray) {
            var off = 0
            while (off < data.size) {
                if (bufLen == 64) {
                    // a full 64-byte block is only compressed when more data follows
                    t += 64
                    compress(buf, false)
                    bufLen = 0
                }
                val n = minOf(64 - bufLen, data.size - off)
                System.arraycopy(data, off, buf, bufLen, n)
                bufLen += n
                off += n
            }
        }

        // keyed input: block of zero-padded key is processed first. When the
        // message itself is empty this key block is the *final* block.
        if (key.isNotEmpty()) {
            val kb = ByteArray(64)
            System.arraycopy(key, 0, kb, 0, key.size)
            t += 64
            if (input.isEmpty()) {
                compress(kb, true)
                val outK = ByteArray(digestSize)
                for (i in 0 until digestSize) {
                    outK[i] = (h[i / 4] ushr (8 * (i % 4))).toByte()
                }
                return outK
            }
            compress(kb, false)
        }
        absorb(input)

        // final block
        for (i in bufLen until 64) buf[i] = 0
        t += bufLen.toLong()
        compress(buf, true)

        val out = ByteArray(digestSize)
        for (i in 0 until digestSize) {
            out[i] = (h[i / 4] ushr (8 * (i % 4))).toByte()
        }
        return out
    }

    private fun g(v: IntArray, a: Int, b: Int, c: Int, d: Int, x: Int, y: Int) {
        v[a] = v[a] + v[b] + x
        v[d] = Integer.rotateRight(v[d] xor v[a], 16)
        v[c] = v[c] + v[d]
        v[b] = Integer.rotateRight(v[b] xor v[c], 12)
        v[a] = v[a] + v[b] + y
        v[d] = Integer.rotateRight(v[d] xor v[a], 8)
        v[c] = v[c] + v[d]
        v[b] = Integer.rotateRight(v[b] xor v[c], 7)
    }
}
