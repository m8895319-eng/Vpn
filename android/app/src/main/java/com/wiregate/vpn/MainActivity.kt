package com.wiregate.vpn

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import com.wiregate.vpn.ui.LoginScreen
import com.wiregate.vpn.ui.MainShell
import com.wiregate.vpn.ui.WireGateTheme

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Session.init(this)

        setContent {
            WireGateTheme {
                var loggedIn by remember {
                    mutableStateOf(
                        Session.prefs.panelUrl.isNotEmpty() && Session.prefs.token != null,
                    )
                }

                if (loggedIn) {
                    MainShell(onLogout = { loggedIn = false })
                } else {
                    LoginScreen(onLoggedIn = { loggedIn = true })
                }
            }
        }
    }
}
