package com.wiregate.vpn.data

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

/** Small SharedPreferences wrapper: session + saved device configs. */
class Prefs(context: Context) {
    private val sp: SharedPreferences =
        context.applicationContext.getSharedPreferences("wiregate", Context.MODE_PRIVATE)

    var panelUrl: String
        get() = sp.getString("panel_url", "") ?: ""
        set(v) = sp.edit().putString("panel_url", v.trim().trimEnd('/')).apply()

    var token: String?
        get() = sp.getString("token", null)
        set(v) = sp.edit().putString("token", v).apply()

    var username: String
        get() = sp.getString("username", "") ?: ""
        set(v) = sp.edit().putString("username", v).apply()

    /** Saved device configs for quick connect (JSON array). */
    fun savedConfigs(): List<SavedConfig> {
        val raw = sp.getString("configs", "[]") ?: "[]"
        return try {
            val arr = JSONArray(raw)
            (0 until arr.length()).map { i ->
                val o = arr.getJSONObject(i)
                SavedConfig(
                    id = o.getInt("id"),
                    name = o.getString("name"),
                    user = o.optString("user", ""),
                    endpoint = o.optString("endpoint", ""),
                    config = o.getString("config"),
                )
            }
        } catch (e: Exception) {
            emptyList()
        }
    }

    fun saveConfig(cfg: SavedConfig) {
        val list = savedConfigs().filterNot { it.id == cfg.id } + cfg
        val arr = JSONArray()
        list.forEach {
            arr.put(
                JSONObject()
                    .put("id", it.id)
                    .put("name", it.name)
                    .put("user", it.user)
                    .put("endpoint", it.endpoint)
                    .put("config", it.config),
            )
        }
        sp.edit().putString("configs", arr.toString()).apply()
    }

    fun removeConfig(id: Int) {
        val list = savedConfigs().filterNot { it.id == id }
        val arr = JSONArray()
        list.forEach {
            arr.put(
                JSONObject()
                    .put("id", it.id)
                    .put("name", it.name)
                    .put("user", it.user)
                    .put("endpoint", it.endpoint)
                    .put("config", it.config),
            )
        }
        sp.edit().putString("configs", arr.toString()).apply()
    }

    fun clearSession() {
        sp.edit().remove("token").remove("username").apply()
    }

    // ---------------------------------------------------- split tunneling
    /**
     * Packages that BYPASS the VPN (user unchecked them on the Apps screen).
     * Empty set = everything goes through the tunnel (default).
     */
    fun bypassedPackages(): Set<String> =
        (sp.getString("bypass_packages", "") ?: "")
            .split('\n')
            .filter { it.isNotBlank() }
            .toSet()

    fun setBypassedPackages(pkgs: Set<String>) {
        sp.edit()
            .putString("bypass_packages", pkgs.sorted().joinToString("\n"))
            .apply()
    }

    /** Last connected config — lets the Apps screen restart the tunnel to apply changes. */
    var lastConfig: String
        get() = sp.getString("last_config", "") ?: ""
        set(v) = sp.edit().putString("last_config", v).apply()

    var lastConfigName: String
        get() = sp.getString("last_config_name", "WireGate VPN") ?: "WireGate VPN"
        set(v) = sp.edit().putString("last_config_name", v).apply()

    data class SavedConfig(
        val id: Int,
        val name: String,
        val user: String,
        val endpoint: String,
        val config: String,
    )
}
