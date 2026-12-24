package com.pcconnect.mobile

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManager
import javax.net.ssl.X509TrustManager

class PcConnection(
    private val pairingInfo: PairingInfo,
    private val onState: (ConnectionStatus) -> Unit,
) : WebSocketListener() {
    private val trustManager = PinnedTrustManager(pairingInfo.certificatePin)
    private val client = OkHttpClient.Builder()
        .sslSocketFactory(createSslContext().socketFactory, trustManager)
        .hostnameVerifier { hostname, session ->
            javax.net.ssl.HttpsURLConnection.getDefaultHostnameVerifier()
                .verify(hostname, session)
        }
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .build()
    private var webSocket: WebSocket? = null
    @Volatile
    private var isPaired = false

    @Volatile
    private var isClosing = false

    fun connect() {
        onState(
            ConnectionStatus(
                ConnectionPhase.CONNECTING,
                "QR code scanned. Connecting securely to the PC…",
            ),
        )
        val request = Request.Builder().url(pairingInfo.url).build()
        webSocket = client.newWebSocket(request, this)
    }

    override fun onOpen(webSocket: WebSocket, response: Response) {
        val pairingRequest = JSONObject()
            .put("type", "pair")
            .put("token", pairingInfo.token)
        if (!webSocket.send(pairingRequest.toString())) {
            onState(ConnectionStatus(ConnectionPhase.ERROR, "Could not send the pairing request."))
            webSocket.close(1008, "Pairing request could not be sent")
        } else {
            onState(
                ConnectionStatus(
                    ConnectionPhase.WAITING_FOR_APPROVAL,
                    "Pairing request sent. Approve this phone in the PC Connect window.",
                ),
            )
        }
    }

    override fun onMessage(webSocket: WebSocket, text: String) {
        try {
            when (JSONObject(text).optString("type")) {
                "paired" -> {
                    isPaired = true
                    onState(
                        ConnectionStatus(
                            ConnectionPhase.CONNECTED,
                            "Connected. Your phone can control this PC.",
                        ),
                    )
                }
                "player_error" -> {
                    val message = JSONObject(text).optString(
                        "message",
                        "Could not send the PotPlayer command.",
                    )
                    onState(ConnectionStatus(ConnectionPhase.CONNECTED, message))
                }
                else -> {
                    onState(
                        ConnectionStatus(
                            ConnectionPhase.ERROR,
                            "The PC sent an unsupported response. Scan a new pairing code.",
                        ),
                    )
                    webSocket.close(1008, "Unsupported server response")
                }
            }
        } catch (_: Exception) {
            onState(
                ConnectionStatus(
                    ConnectionPhase.ERROR,
                    "The PC sent an invalid response. Scan a new pairing code.",
                ),
            )
            webSocket.close(1008, "Invalid server response")
        }
    }

    override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
        webSocket.close(code, reason)
        if (!isClosing) {
            val message = if (reason.isBlank()) {
                "The PC disconnected. Scan a new pairing code to reconnect."
            } else {
                "PC Connect closed the pairing: $reason"
            }
            onState(ConnectionStatus(ConnectionPhase.ERROR, message))
        }
    }

    override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
        if (!isClosing) {
            onState(ConnectionStatus(ConnectionPhase.ERROR, connectionFailureMessage(t)))
        }
    }

    fun sendMove(dx: Float, dy: Float) = sendEvent(
        JSONObject().put("type", "move").put("dx", dx.toDouble()).put("dy", dy.toDouble()),
    )

    fun sendScroll(dy: Float) = sendEvent(
        JSONObject().put("type", "scroll").put("dy", dy.toDouble()),
    )

    fun sendClick(button: String = "left") = sendEvent(
        JSONObject().put("type", "click").put("button", button),
    )

    fun sendText(text: String) {
        if (text.isNotBlank()) {
            text.chunked(100).forEach { chunk ->
                sendEvent(JSONObject().put("type", "text").put("text", chunk))
            }
        }
    }

    fun sendKey(key: String) = sendEvent(JSONObject().put("type", "key").put("key", key))

    fun sendPotPlayerAction(action: String) = sendEvent(
        JSONObject().put("type", "potplayer").put("action", action),
    )

    fun close() {
        isClosing = true
        isPaired = false
        webSocket?.close(1000, "Phone disconnected")
        client.dispatcher.cancelAll()
        client.connectionPool.evictAll()
    }

    private fun sendEvent(event: JSONObject) {
        if (isPaired) {
            webSocket?.send(event.toString())
        }
    }

    private fun createSslContext(): SSLContext {
        val context = SSLContext.getInstance("TLS")
        context.init(null, arrayOf<TrustManager>(trustManager), null)
        return context
    }

    private fun connectionFailureMessage(error: Throwable): String {
        var cause: Throwable? = error
        while (cause != null) {
            if (
                cause is javax.net.ssl.SSLHandshakeException ||
                cause is javax.net.ssl.SSLPeerUnverifiedException
            ) {
                return "The PC certificate could not be verified. Scan a fresh pairing code."
            }
            if (
                cause is java.net.UnknownHostException ||
                cause is java.net.ConnectException ||
                cause is java.net.SocketTimeoutException
            ) {
                return "Could not reach the PC. Check that both devices are on the same Wi-Fi and scan a fresh code."
            }
            cause = cause.cause
        }
        return "Could not connect to the PC. Check its PC Connect window and scan a fresh pairing code."
    }
}
