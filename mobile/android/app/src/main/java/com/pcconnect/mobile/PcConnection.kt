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
    private val onState: (String, Boolean) -> Unit,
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
        onState("Connecting securely to the PC…", false)
        val request = Request.Builder().url(pairingInfo.url).build()
        webSocket = client.newWebSocket(request, this)
    }

    override fun onOpen(webSocket: WebSocket, response: Response) {
        val pairingRequest = JSONObject()
            .put("type", "pair")
            .put("token", pairingInfo.token)
        if (!webSocket.send(pairingRequest.toString())) {
            onState("Could not send the pairing request.", false)
            webSocket.close(1008, "Pairing request could not be sent")
        } else {
            onState("Waiting for you to approve this phone on the PC…", false)
        }
    }

    override fun onMessage(webSocket: WebSocket, text: String) {
        try {
            when (JSONObject(text).optString("type")) {
                "paired" -> {
                    isPaired = true
                    onState("Connected. Your phone can control this PC.", true)
                }
                else -> {
                    onState("The PC sent an unsupported response.", false)
                    webSocket.close(1008, "Unsupported server response")
                }
            }
        } catch (_: Exception) {
            onState("The PC sent an invalid response.", false)
            webSocket.close(1008, "Invalid server response")
        }
    }

    override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
        webSocket.close(code, reason)
        if (!isClosing) {
            onState("The PC disconnected.", false)
        }
    }

    override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
        if (!isClosing) {
            val message = if (t is javax.net.ssl.SSLHandshakeException) {
                "The PC certificate could not be verified. Scan a fresh pairing code."
            } else {
                "Could not connect. Check that the PC and phone share Wi-Fi and scan a fresh code."
            }
            onState(message, false)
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

    fun close() {
        isClosing = true
        isPaired = false
        webSocket?.close(1000, "Phone disconnected")
        client.dispatcher.cancelAll()
        client.connectionPool.evictAll()
        onState("Disconnected.", false)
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
}
