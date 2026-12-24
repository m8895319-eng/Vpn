package com.wiregate.vpn

import android.content.Context
import java.io.File
import java.io.PrintWriter
import java.io.StringWriter
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Last-chance crash recorder: the global uncaught-exception handler writes the
 * stack trace to filesDir/last_crash.txt before the process dies, so the user
 * can read / share it from Settings → Diagnostics on the next launch.
 */
object CrashLog {

    private const val FILE_NAME = "last_crash.txt"

    fun file(context: Context): File = File(context.filesDir, FILE_NAME)

    fun record(context: Context, thread: Thread, error: Throwable): String {
        val sw = StringWriter()
        error.printStackTrace(PrintWriter(sw))
        val stamp = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date())
        val text = buildString {
            appendLine("WireGate VPN crash report")
            appendLine("time: $stamp")
            appendLine("thread: ${thread.name}")
            appendLine("device: ${android.os.Build.MANUFACTURER} ${android.os.Build.MODEL} " +
                "(Android ${android.os.Build.VERSION.RELEASE}, API ${android.os.Build.VERSION.SDK_INT})")
            appendLine("---- stack trace ----")
            append(sw.toString())
        }
        runCatching { file(context).writeText(text) }
        return text
    }

    fun read(context: Context): String? =
        runCatching { file(context).takeIf { it.exists() }?.readText() }.getOrNull()

    fun clear(context: Context) {
        runCatching { file(context).delete() }
    }
}
