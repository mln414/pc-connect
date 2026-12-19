package com.pcconnect.mobile

import org.json.JSONObject
import java.net.URI
import java.net.InetAddress

data class PairingInfo(
    val url: String,
    val certificatePin: String,
    val token: String,
) {
    companion object {
        fun parse(qrContents: String): PairingInfo {
            val payload = JSONObject(qrContents)
            val url = payload.getString("url")
            val pin = payload.getString("pin")
            val token = payload.getString("token")
            val endpoint = URI(url)
            val host = endpoint.host.orEmpty()
            val octets = host.split(".")
            require(octets.size == 4 && octets.all { octet ->
                octet.isNotEmpty() &&
                    octet.all { it in '0'..'9' } &&
                    (octet.toIntOrNull()?.let { it in 0..255 } == true)
            }) { "The pairing code must point directly to a private IPv4 address." }
            val address = InetAddress.getByName(host)
            require(endpoint.scheme == "wss") { "The pairing code must use a secure connection." }
            require(
                address.isSiteLocalAddress &&
                    !address.isLoopbackAddress &&
                    !address.isLinkLocalAddress,
            ) {
                "The pairing code must point to a private local network."
            }
            require(
                endpoint.rawUserInfo == null &&
                    endpoint.rawQuery == null &&
                    endpoint.rawFragment == null &&
                    endpoint.rawPath.isNullOrEmpty() &&
                    endpoint.port in 1..65535,
            ) {
                "The pairing code has an invalid PC address."
            }
            require(pin.matches(Regex("^[a-fA-F0-9]{64}$"))) {
                "The pairing code has an invalid certificate pin."
            }
            require(token.matches(Regex("^[a-fA-F0-9]{64}$"))) {
                "The pairing code has an invalid or expired pairing code."
            }
            return PairingInfo(url, pin.lowercase(), token)
        }
    }
}
