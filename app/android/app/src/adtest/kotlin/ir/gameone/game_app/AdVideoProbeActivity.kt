package ir.gameone.game_app

import android.app.Activity
import android.os.Bundle
import android.util.Log
import android.view.LayoutInflater
import android.widget.TextView
import android.widget.VideoView
import com.adivery.sdk.R
import java.io.File

/**
 * The regression test of [WatchedVideoView], for tool/emulator_adtest.py, with
 * no network and no ad. It does what the SDK's screen does with a video file
 * that is not there: the SDK's own layout, and an error listener that replaces
 * the content at once. With the extra `bare`, the view is the framework's,
 * which crashes below API 26: the proof that the test can fail.
 *
 * Only in the adtest build, which is never published; not exported, in a process
 * of its own.
 */
class AdVideoProbeActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!intent.getBooleanExtra("bare", false)) AdScreenWatch.install(this)
        val root = LayoutInflater.from(this).inflate(R.layout.adivery_video_player, null)
        setContentView(root)
        val video = root.findViewById<VideoView>(R.id.adivery_video_player)
        video.setOnErrorListener { _, _, _ ->
            setContentView(TextView(this))
            Log.i(TAG, "probe: the error listener replaced the view")
            true
        }
        Log.i(TAG, "probe: watched view ${video is WatchedVideoView}")
        video.setVideoPath(File(cacheDir, "no-such-video").path)
    }

    private companion object {
        const val TAG = "GameAds"
    }
}
