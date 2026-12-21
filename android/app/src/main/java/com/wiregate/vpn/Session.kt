package com.wiregate.vpn

import android.content.Context
import com.wiregate.vpn.api.PanelApi
import com.wiregate.vpn.data.Prefs

/** App-wide panel API singleton (initialized at app start / login). */
object Session {
    lateinit var prefs: Prefs
        private set
    var api: PanelApi? = null

    fun init(context: Context) {
        if (!::prefs.isInitialized) {
            prefs = Prefs(context.applicationContext)
        }
        if (api == null && prefs.panelUrl.isNotEmpty() && prefs.token != null) {
            api = PanelApi(prefs.panelUrl, prefs.token)
        }
    }

    fun login(context: Context, url: String, user: String, pass: String) {
        init(context)
        prefs.panelUrl = url
        val a = PanelApi(url)
        a.login(user, pass)
        prefs.token = a.token
        prefs.username = user
        api = a
    }

    fun logout() {
        prefs.clearSession()
        api = null
    }
}
