package com.wiregate.vpn.api

import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.net.HttpURLConnection
import java.net.URL

/**
 * Minimal REST client for the WireGate control panel.
 * Uses HttpURLConnection + org.json — zero third-party dependencies.
 */
class PanelApi(var baseUrl: String, var token: String? = null) {

    class ApiException(val code: Int, message: String) : Exception(message)

    private fun request(
        method: String,
        path: String,
        body: String? = null,
        auth: Boolean = true,
    ): Pair<Int, String> {
        val url = URL(baseUrl.trimEnd('/') + path)
        val conn = url.openConnection() as HttpURLConnection
        try {
            conn.requestMethod = method
            conn.connectTimeout = 10_000
            conn.readTimeout = 15_000
            conn.setRequestProperty("Accept", "application/json")
            if (auth && token != null) {
                conn.setRequestProperty("Authorization", "Bearer $token")
            }
            if (body != null) {
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json")
                conn.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            }
            val code = conn.responseCode
            val stream = if (code in 200..399) conn.inputStream else conn.errorStream
            val text = stream?.bufferedReader()?.use(BufferedReader::readText) ?: ""
            return code to text
        } finally {
            conn.disconnect()
        }
    }

    /** Authenticated request that throws ApiException on non-2xx. */
    private fun ok(method: String, path: String, body: String? = null): String {
        val (code, text) = request(method, path, body)
        if (code !in 200..399) {
            val detail = try {
                JSONObject(text).optString("detail", text)
            } catch (e: Exception) {
                text.ifEmpty { "HTTP $code" }
            }
            if (code == 401) token = null
            throw ApiException(code, detail)
        }
        return text
    }

    private fun obj(method: String, path: String, body: String? = null): JSONObject =
        JSONObject(ok(method, path, body).ifBlank { "{}" })

    // ---------------------------------------------------------------- auth
    fun login(username: String, password: String): String {
        val body = JSONObject()
            .put("username", username)
            .put("password", password)
            .toString()
        val (code, text) = request("POST", "/api/auth/login", body, auth = false)
        if (code != 200) {
            throw ApiException(code, "Invalid credentials or panel unreachable")
        }
        val tok = JSONObject(text).getString("access_token")
        token = tok
        return tok
    }

    fun me(): JSONObject = obj("GET", "/api/auth/me")

    // ------------------------------------------------------------- queries
    fun dashboard(): JSONObject = obj("GET", "/api/dashboard")

    fun users(): JSONArray = JSONArray(ok("GET", "/api/users"))

    fun user(id: Int): JSONObject = obj("GET", "/api/users/$id")

    fun servers(): JSONArray = JSONArray(ok("GET", "/api/servers"))

    // ------------------------------------------------------------- devices
    fun deviceConfig(id: Int): String {
        val (code, text) = request("GET", "/api/devices/$id/config")
        if (code !in 200..399) throw ApiException(code, "config download failed")
        return text
    }

    fun deviceQrB64(id: Int): String {
        val text = ok("GET", "/api/devices/$id/qr")
        return JSONObject(text).getString("png_base64")
    }

    /** Happ-compatible vless:// link (plain text response). */
    fun deviceVless(id: Int): String {
        val (code, text) = request("GET", "/api/devices/$id/vless")
        if (code !in 200..399) throw ApiException(code, "vless link unavailable")
        return text.trim()
    }

    fun setDeviceBlocked(id: Int, blocked: Boolean): JSONObject =
        obj("PATCH", "/api/devices/$id", JSONObject().put("blocked", blocked).toString())

    // --------------------------------------------------------------- user
    fun changePassword(current: String, newPassword: String): JSONObject =
        obj(
            "POST", "/api/auth/password",
            JSONObject()
                .put("current_password", current)
                .put("new_password", newPassword)
                .toString(),
        )
}
