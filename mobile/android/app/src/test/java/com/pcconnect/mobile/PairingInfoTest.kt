package com.pcconnect.mobile

import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.Assert.assertThrows
import org.json.JSONObject

class PairingInfoTest {
    private val validPin = "a".repeat(64)
    private val validToken = "b".repeat(64)

    @Test
    fun parsesSecurePairingPayload() {
        val pairing = PairingInfo.parse(
            JSONObject()
                .put("url", "wss://192.168.1.42:8765")
                .put("pin", validPin.uppercase())
                .put("token", validToken)
                .toString(),
        )

        assertEquals("wss://192.168.1.42:8765", pairing.url)
        assertEquals(validPin, pairing.certificatePin)
        assertEquals(validToken, pairing.token)
    }

    @Test
    fun rejectsUnencryptedConnections() {
        assertThrows(IllegalArgumentException::class.java) {
            PairingInfo.parse(
                JSONObject()
                    .put("url", "ws://192.168.1.42:8765")
                    .put("pin", validPin)
                    .put("token", validToken)
                    .toString(),
            )
        }
    }

    @Test
    fun rejectsMalformedCertificatePinsAndTokens() {
        assertThrows(IllegalArgumentException::class.java) {
            PairingInfo.parse(
                JSONObject()
                    .put("url", "wss://192.168.1.42:8765")
                    .put("pin", "not-a-fingerprint")
                    .put("token", validToken)
                    .toString(),
            )
        }
        assertThrows(IllegalArgumentException::class.java) {
            PairingInfo.parse(
                JSONObject()
                    .put("url", "wss://192.168.1.42:8765")
                    .put("pin", validPin)
                    .put("token", "expired")
                    .toString(),
            )
        }
    }

    @Test
    fun rejectsNonPrivateHostsAndUrlsWithExtraComponents() {
        assertThrows(IllegalArgumentException::class.java) {
            PairingInfo.parse(
                JSONObject()
                    .put("url", "wss://8.8.8.8:8765")
                    .put("pin", validPin)
                    .put("token", validToken)
                    .toString(),
            )
        }
        assertThrows(IllegalArgumentException::class.java) {
            PairingInfo.parse(
                JSONObject()
                    .put("url", "wss://192.168.1.42:8765/example")
                    .put("pin", validPin)
                    .put("token", validToken)
                    .toString(),
            )
        }
        assertThrows(IllegalArgumentException::class.java) {
            PairingInfo.parse(
                JSONObject()
                    .put("url", "wss://pc-connect.example:8765")
                    .put("pin", validPin)
                    .put("token", validToken)
                    .toString(),
            )
        }
    }
}
