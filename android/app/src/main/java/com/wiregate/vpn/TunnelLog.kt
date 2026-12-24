package com.wiregate.vpn

import android.content.Context
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Tiny rolling log for the tunnel: what was sent, to which endpoint, and which
 * socket errors happened. Shown in Settings → Diagnostics so a "connected but
 * nothing loads" state can be diagnosed from the device itself.
 */
object TunnelLog {

    private const val FILE_NAME = "tunnel.log"
    private const val MAX_BYTES = 64 * 1024

    private val stamp = SimpleDateFormat("HH:mm:ss.SSS", Locale.US)

    private fun file(context: Context) = File(context.filesDir, FILE_NAME)

    @Synchronized
    fun line(context: Context, message: String) {
        val entry = "${stamp.format(Date())}  $message\n"
        runCatching {
            val f = file(context)
            if (f.length() > MAX_BYTES) {
                val keep = f.readLines().takeLast(200)
                f.writeText(keep.joinToString("\n", postfix = "\n"))
            }
            f.appendText(entry)
        }
    }

    fun read(context: Context): String? =
        runCatching { file(context).takeIf { it.exists() }?.readText() }.getOrNull()

    fun clear(context: Context) {
        runCatching { file(context).delete() }
    }
}
