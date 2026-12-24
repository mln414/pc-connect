package com.pcconnect.mobile

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                Surface(modifier = Modifier.fillMaxSize()) {
                    ControllerScreen()
                }
            }
        }
    }
}

@androidx.compose.runtime.Composable
private fun ControllerScreen() {
    val activity = LocalContext.current as ComponentActivity
    var status by remember { mutableStateOf(ConnectionStatus.Ready) }
    val isConnected = status.isConnected
    var connection by remember { mutableStateOf<PcConnection?>(null) }
    var typedText by remember { mutableStateOf("") }
    var selectedPanel by remember { mutableIntStateOf(0) }

    val qrScanner = rememberLauncherForActivityResult(ScanContract()) { result ->
        val scannedContents = result.contents
        if (scannedContents == null) {
            status = ConnectionStatus(
                ConnectionPhase.READY,
                "No QR code was read. Keep the PC Connect QR code fully in view and try again.",
            )
        } else {
            status = ConnectionStatus(
                ConnectionPhase.CONNECTING,
                "QR code scanned. Checking the PC address and security code…",
            )
            try {
                val info = PairingInfo.parse(scannedContents)
                connection?.close()
                selectedPanel = 0
                val newConnection = PcConnection(info) { nextStatus ->
                    activity.runOnUiThread {
                        status = nextStatus
                    }
                }
                connection = newConnection
                newConnection.connect()
            } catch (error: Exception) {
                status = ConnectionStatus(
                    ConnectionPhase.ERROR,
                    error.message ?: "This is not a valid PC Connect pairing code. Scan the code shown in the PC app.",
                )
            }
        }
    }

    val latestConnection = rememberUpdatedState(connection)
    DisposableEffect(Unit) {
        onDispose { latestConnection.value?.close() }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Text(
            "PC Connect",
            style = MaterialTheme.typography.headlineMedium,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth(),
        )
        Card(modifier = Modifier.fillMaxWidth()) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(16.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (status.isPending) {
                    CircularProgressIndicator()
                }
                Text(
                    status.message,
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
        }
        if (!isConnected) {
            Button(
                modifier = Modifier.fillMaxWidth(),
                onClick = {
                    status = ConnectionStatus(
                        ConnectionPhase.SCANNING,
                        "Scan the PC Connect pairing code.",
                    )
                    val options = ScanOptions()
                        .setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                        .setPrompt("Scan the PC Connect code shown on your PC")
                        .setBeepEnabled(false)
                        .setOrientationLocked(false)
                    qrScanner.launch(options)
                },
            ) {
                Text(
                    if (status.isPending) {
                        "Scan pairing code again"
                    } else {
                        "Scan PC pairing code"
                    },
                )
            }
            Text(
                "Connect your phone and PC to the same Wi-Fi network. Approve pairing on the PC.",
                style = MaterialTheme.typography.bodySmall,
                textAlign = TextAlign.Center,
                modifier = Modifier.fillMaxWidth(),
            )
        } else {
            TabRow(selectedTabIndex = selectedPanel) {
                Tab(
                    selected = selectedPanel == 0,
                    onClick = { selectedPanel = 0 },
                    text = { Text("Mouse & keyboard") },
                )
                Tab(
                    selected = selectedPanel == 1,
                    onClick = { selectedPanel = 1 },
                    text = { Text("PotPlayer") },
                )
            }
            if (selectedPanel == 0) {
                Touchpad(connection)
                Text("Two fingers scroll. Tap to click.", style = MaterialTheme.typography.bodySmall)

                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    KeyButton("Tab", "TAB", connection)
                    KeyButton("Enter", "ENTER", connection)
                    KeyButton("Backspace", "BACKSPACE", connection)
                    KeyButton("Esc", "ESCAPE", connection)
                    KeyButton("←", "ARROW_LEFT", connection)
                    KeyButton("↓", "ARROW_DOWN", connection)
                    KeyButton("↑", "ARROW_UP", connection)
                    KeyButton("→", "ARROW_RIGHT", connection)
                }

                TextField(
                    value = typedText,
                    onValueChange = { typedText = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Type text to send to the PC") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                    keyboardActions = KeyboardActions(
                        onSend = {
                            connection?.sendText(typedText)
                            typedText = ""
                        },
                    ),
                )
                Button(
                    modifier = Modifier.fillMaxWidth(),
                    enabled = typedText.isNotEmpty(),
                    onClick = {
                        connection?.sendText(typedText)
                        typedText = ""
                    },
                ) {
                    Text("Send text")
                }
            } else {
                PotPlayerPanel(connection)
            }
            OutlinedButton(
                modifier = Modifier.fillMaxWidth(),
                onClick = {
                    connection?.close()
                    connection = null
                    status = ConnectionStatus(
                        ConnectionPhase.READY,
                        "Disconnected. Restart PC Connect on the PC, then scan its current QR code.",
                    )
                },
            ) {
                Text("Disconnect")
            }
        }
    }
}

@androidx.compose.runtime.Composable
private fun KeyButton(label: String, key: String, connection: PcConnection?) {
    OutlinedButton(onClick = { connection?.sendKey(key) }) {
        Text(label)
    }
}

@androidx.compose.runtime.Composable
private fun Touchpad(connection: PcConnection?) {
    Card(
        modifier = Modifier
            .fillMaxWidth()
            .height(260.dp)
            .pointerInput(connection) {
                awaitEachGesture {
                    val first = awaitFirstDown(requireUnconsumed = false)
                    var previous = first.position
                    var moved = false
                    var multiFinger = false
                    var previousAverageY: Float? = null
                    do {
                        val event = awaitPointerEvent()
                        val pressed = event.changes.filter { it.pressed }
                        if (pressed.size >= 2) {
                            multiFinger = true
                            val averageY = pressed.map { it.position.y }.average().toFloat()
                            val priorY = previousAverageY
                            if (priorY != null) {
                                val delta = averageY - priorY
                                if (kotlin.math.abs(delta) >= 1f) {
                                    connection?.sendScroll(-delta / 40f)
                                }
                            }
                            previousAverageY = averageY
                            event.changes.forEach { it.consume() }
                        } else if (pressed.size == 1) {
                            previousAverageY = null
                            val change = pressed.first()
                            val delta = change.position - previous
                            if (delta.getDistance() >= 1f) {
                                moved = true
                                connection?.sendMove(delta.x * 1.4f, delta.y * 1.4f)
                                previous = change.position
                            }
                            change.consume()
                        }
                    } while (event.changes.any { it.pressed })
                    if (!moved && !multiFinger) {
                        connection?.sendClick("left")
                    }
                }
            },
        shape = RoundedCornerShape(20.dp),
    ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(Color(0xFFE9EEF8)),
            contentAlignment = Alignment.Center,
        ) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text("Touchpad", style = MaterialTheme.typography.titleLarge)
                Spacer(Modifier.height(6.dp))
                Text("Drag to move · two fingers to scroll · tap to click")
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { connection?.sendClick("left") }) {
                        Text("Left click")
                    }
                    OutlinedButton(onClick = { connection?.sendClick("right") }) {
                        Text("Right click")
                    }
                }
            }
        }
    }
}
