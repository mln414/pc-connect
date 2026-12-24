package com.pcconnect.mobile

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

@Composable
fun PotPlayerPanel(connection: PcConnection?) {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("PotPlayer remote", style = MaterialTheme.typography.titleLarge)
        Text(
            "Controls target PotPlayer and bring it to the front. Picture brightness changes the video, not your monitor.",
            style = MaterialTheme.typography.bodySmall,
        )

        PotPlayerSection(title = "Playback") {
            PotPlayerButtonRow(
                connection,
                "Previous" to "previous_file",
                "− 5 sec" to "seek_backward",
                "Play / pause" to "play_pause",
                "+ 5 sec" to "seek_forward",
                "Next" to "next_file",
            )
            PotPlayerButtonRow(
                connection,
                "Speed −" to "speed_down",
                "Normal speed" to "speed_reset",
                "Speed +" to "speed_up",
                "Fullscreen" to "fullscreen",
            )
        }

        PotPlayerSection(title = "Volume and picture") {
            PotPlayerButtonRow(
                connection,
                "Volume −" to "volume_down",
                "Mute" to "mute",
                "Volume +" to "volume_up",
            )
            PotPlayerButtonRow(
                connection,
                "Brightness −" to "brightness_down",
                "Reset brightness" to "brightness_reset",
                "Brightness +" to "brightness_up",
            )
        }

        PotPlayerSection(title = "Video position") {
            PotPlayerButtonRow(
                connection,
                "Move up" to "video_position_up",
                "Center" to "video_position_reset",
                "Move down" to "video_position_down",
            )
        }

        PotPlayerSection(title = "Subtitles") {
            PotPlayerButtonRow(
                connection,
                "Move up" to "subtitle_position_up",
                "Center" to "subtitle_position_reset",
                "Move down" to "subtitle_position_down",
            )
            PotPlayerButtonRow(
                connection,
                "Smaller" to "subtitle_size_down",
                "Show / hide" to "subtitle_toggle",
                "Larger" to "subtitle_size_up",
            )
        }

        PotPlayerSection(title = "Audio track") {
            PotPlayerButtonRow(connection, "Open audio tracks" to "audio_track_menu")
            PotPlayerButtonRow(
                connection,
                "Track ↑" to "track_up",
                "Track ↓" to "track_down",
                "Select" to "track_select",
                "Cancel" to "track_cancel",
            )
        }

        PotPlayerSection(title = "Subtitle track") {
            PotPlayerButtonRow(connection, "Open subtitle tracks" to "subtitle_track_menu")
            PotPlayerButtonRow(
                connection,
                "Track ↑" to "track_up",
                "Track ↓" to "track_down",
                "Select" to "track_select",
                "Cancel" to "track_cancel",
            )
        }

        Text(
            "Track menus open on the PC. Use Track ↑ / ↓ and Select while the menu is open. PotPlayer must be running.",
            style = MaterialTheme.typography.bodySmall,
        )
    }
}

@Composable
private fun PotPlayerSection(title: String, content: @Composable () -> Unit) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text(title, style = MaterialTheme.typography.titleMedium)
            content()
        }
    }
}

@Composable
private fun PotPlayerButtonRow(
    connection: PcConnection?,
    vararg actions: Pair<String, String>,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        actions.forEach { (label, action) ->
            OutlinedButton(
                enabled = connection != null,
                onClick = { connection?.sendPotPlayerAction(action) },
            ) {
                Text(label)
            }
        }
    }
}
