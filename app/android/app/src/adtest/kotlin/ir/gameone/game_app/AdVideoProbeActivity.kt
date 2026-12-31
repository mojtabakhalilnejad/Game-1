package ir.gameone.game_app

import android.app.Activity
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.LayoutInflater
import android.widget.TextView
import android.widget.VideoView
import com.adivery.sdk.R
import java.io.File
import ir.gameone.game_app.R as AppR

/**
 * The tests of [WatchedVideoView], for tool/emulator_adtest.py, with no network
 * and no ad. It does what the SDK's screen does with its video: the SDK's own
 * layout, listeners set before the path, and an error listener that replaces
 * the content at once. The extra `mode` says what happens to the file:
 *
 * - `bare`: not there, and the view is the framework's, which crashes below
 *   API 26: the proof that `open` can fail.
 * - `open`: not there and opened at once, so the error comes from inside
 *   `surfaceCreated`.
 * - `late`: it arrives in three parts; it must be waited for, then played.
 * - `never`: only its first part arrives; it must be given up.
 *
 * Only in the adtest build, which is never published; not exported, in a process
 * of its own. The video is our own, made with ffmpeg's test picture.
 */
class AdVideoProbeActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val mode = intent.getStringExtra("mode")
        if (mode != "bare") AdScreenWatch.install(this)
        val root = LayoutInflater.from(this).inflate(R.layout.adivery_video_player, null)
        setContentView(root)
        val video = root.findViewById<VideoView>(R.id.adivery_video_player)
        video.setOnPreparedListener { it.start() }
        video.setOnCompletionListener { Log.i(TAG, "probe: completed") }
        video.setOnErrorListener { _, _, _ ->
            setContentView(TextView(this))
            Log.i(TAG, "probe: the error listener replaced the view")
            true
        }
        Log.i(TAG, "probe: watched view ${video is WatchedVideoView}")
        if (mode == "open") (video as? WatchedVideoView)?.waitsForFiles = false
        val file = File(cacheDir, "probe-video")
        file.delete()
        if (mode == "late" || mode == "never") {
            val bytes = resources.openRawResource(AppR.raw.ad_probe_video).use { it.readBytes() }
            val third = bytes.size / 3
            part(1) { file.writeBytes(bytes.copyOfRange(0, third)) }
            if (mode == "late") {
                part(2) { file.appendBytes(bytes.copyOfRange(third, 2 * third)) }
                part(3) {
                    Log.i(TAG, "probe: the last part")
                    file.appendBytes(bytes.copyOfRange(2 * third, bytes.size))
                }
            }
        }
        video.setVideoPath(file.path)
    }

    private fun part(number: Int, write: () -> Unit) {
        main.postDelayed({ write() }, number * PART_MILLISECONDS)
    }

    private companion object {
        const val TAG = "GameAds"
        const val PART_MILLISECONDS = 2000L
    }
}
