package com.pcconnect.mobile

import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.X509TrustManager

class PinnedTrustManager(private val expectedFingerprint: String) : X509TrustManager {
    private val expectedBytes = expectedFingerprint.chunked(2)
        .map { it.toInt(16).toByte() }
        .toByteArray()

    override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {
        throw CertificateException("Client certificates are not used by PC Connect.")
    }

    override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
        val certificate = chain?.firstOrNull()
            ?: throw CertificateException("The PC did not provide a certificate.")
        certificate.checkValidity()
        val actualBytes = MessageDigest.getInstance("SHA-256").digest(certificate.encoded)
        if (!MessageDigest.isEqual(expectedBytes, actualBytes)) {
            throw CertificateException("The PC certificate does not match the scanned pairing code.")
        }
    }

    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
}
