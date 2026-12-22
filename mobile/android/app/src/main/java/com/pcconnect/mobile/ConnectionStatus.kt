package com.pcconnect.mobile

enum class ConnectionPhase {
    READY,
    SCANNING,
    CONNECTING,
    WAITING_FOR_APPROVAL,
    CONNECTED,
    ERROR,
}

data class ConnectionStatus(
    val phase: ConnectionPhase,
    val message: String,
) {
    val isConnected: Boolean
        get() = phase == ConnectionPhase.CONNECTED

    val isPending: Boolean
        get() = phase == ConnectionPhase.SCANNING ||
            phase == ConnectionPhase.CONNECTING ||
            phase == ConnectionPhase.WAITING_FOR_APPROVAL

    companion object {
        val Ready = ConnectionStatus(
            ConnectionPhase.READY,
            "Scan the pairing code shown in the PC Connect window.",
        )
    }
}
