package com.wiregate.vpn.vpn

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** Observable VPN state, shared between the service and the UI. */
object VpnState {

    enum class Status { DISCONNECTED, CONNECTING, CONNECTED, ERROR }

    data class Snapshot(
        val status: Status = Status.DISCONNECTED,
        val sessionName: String = "",
        val endpoint: String = "",
        val lastHandshakeMs: Long = 0L,
        val txBytes: Long = 0L,
        val rxBytes: Long = 0L,
        val error: String = "",
    )

    private val _state = MutableStateFlow(Snapshot())
    val state: StateFlow<Snapshot> = _state

    fun set(s: Snapshot) {
        _state.value = s
    }

    fun update(transform: (Snapshot) -> Snapshot) {
        _state.value = transform(_state.value)
    }

    fun status(st: Status, error: String = "") {
        _state.value = _state.value.copy(status = st, error = error)
    }
}
