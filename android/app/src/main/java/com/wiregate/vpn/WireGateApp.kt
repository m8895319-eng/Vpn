package com.wiregate.vpn

import android.app.Application

/**
 * Application entry point. Installs a crash recorder so a fatal error leaves a
 * readable trace on disk (Settings → Diagnostics) instead of an opaque
 * "the app has stopped" dialog.
 */
class WireGateApp : Application() {

    override fun onCreate() {
        super.onCreate()
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, error ->
            runCatching { CrashLog.record(this, thread, error) }
            previous?.uncaughtException(thread, error)
        }
        runCatching { Session.init(this) }
    }
}
