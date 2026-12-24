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

    class ConnectionStatusTest {
        @Test
        fun reportsPendingConnectionPhases() {
            listOf(
                ConnectionPhase.SCANNING,
                ConnectionPhase.CONNECTING,
                ConnectionPhase.WAITING_FOR_APPROVAL,
            ).forEach { phase ->
                assertEquals(true, ConnectionStatus(phase, "pending").isPending)
            }
        }

        @Test
        fun reportsConnectedAndReadyPhases() {
            assertEquals(
                true,
                ConnectionStatus(ConnectionPhase.CONNECTED, "connected").isConnected,
            )
            assertEquals(false, ConnectionStatus.Ready.isConnected)
            assertEquals(false, ConnectionStatus.Ready.isPending)
        }
    }

    class PcConnectionCloseTest {
        @Test
        fun closingTransportDoesNotReplaceTheCurrentPairingStatus() {
            val statuses = mutableListOf<ConnectionStatus>()
            val pairingInfo = PairingInfo(
                url = "wss://192.168.1.42:8765",
                certificatePin = "a".repeat(64),
                token = "b".repeat(64),
            )
            val connection = PcConnection(pairingInfo, statuses::add)

            connection.close()

            assertEquals(emptyList<ConnectionStatus>(), statuses)
        }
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
