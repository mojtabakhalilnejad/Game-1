package ir.gameone.game_app

import android.app.Activity
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.View
import android.widget.TextView

/**
 * The tests of [WatchedVideoView], for tool/emulator_adtest.py, on the SDK's own
 * video screen ([SdkVideoScreen]) with no network and no ad. When the SDK is
 * done with the video it goes on to its end page; here the content is replaced
 * the same way, and what the SDK decided is logged. The extra `mode` says what
 * happens to the file:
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
    private var screen: SdkVideoScreen? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val mode = intent.getStringExtra("mode")
        if (mode != "bare") AdScreenWatch.install(this, waitsForFiles = mode != "open")
        val sdk = SdkVideoScreen(this) {
            val status = screen?.status()
            screen = null
            setContentView(TextView(this))
            Log.i(TAG, "probe: finished $status completed ${AdScreenWatch.facts()["completed"]}")
        }
        screen = sdk
        val file = sdk.file
        file.delete()
        if (mode == "late" || mode == "never") {
            val bytes = resources.openRawResource(R.raw.ad_probe_video).use { it.readBytes() }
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
        sdk.create()
        val video = findViewById<View>(com.adivery.sdk.R.id.adivery_video_player)
        Log.i(TAG, "probe: watched view ${video is WatchedVideoView}")
    }

    override fun onResume() {
        super.onResume()
        screen?.resume()
    }

    override fun onPause() {
        screen?.pause()
        super.onPause()
    }

    override fun onDestroy() {
        screen?.destroy()
        super.onDestroy()
    }

    private fun part(number: Int, write: () -> Unit) {
        main.postDelayed({ write() }, number * PART_MILLISECONDS)
    }

    private companion object {
        const val TAG = "GameAds"
        const val PART_MILLISECONDS = 2000L
    }
}
