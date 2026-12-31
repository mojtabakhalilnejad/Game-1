package ir.gameone.game_app

import android.app.Activity
import android.app.Application
import android.content.Context
import android.media.MediaPlayer
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.AttributeSet
import android.util.Log
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.VideoView
import com.adivery.sdk.networks.adivery.AdActivity

private const val TAG = "GameAds"

/** How one video of an ad went. */
class VideoPlay {
    var completed = false
    var failed = false
}

/**
 * The `VideoView` the SDK's video layout gets instead of the framework's, in
 * Android's public API only. SDK 4.10.1, as read in its code:
 *
 * - Its error listener replaces the screen's content at once. `VideoView` calls
 *   it from inside `surfaceCreated` when the file cannot be opened, and below
 *   API 26 `SurfaceView` then crashes. So the listener is posted.
 * - It counts a video as watched when it completes, or when its own progress
 *   check sees at most a second left, and then removes this view, maybe before
 *   completion. That check reads [getCurrentPosition] and `getDuration`, so the
 *   same numbers are judged here.
 */
class WatchedVideoView(
    context: Context,
    attributes: AttributeSet?,
    private val activity: Activity,
    val play: VideoPlay,
) : VideoView(context, attributes) {
    private val main = Handler(Looper.getMainLooper())

    override fun setOnPreparedListener(listener: MediaPlayer.OnPreparedListener?) {
        super.setOnPreparedListener { player ->
            Log.i(TAG, "ad video: playing")
            listener?.onPrepared(player)
        }
    }

    override fun setOnCompletionListener(listener: MediaPlayer.OnCompletionListener?) {
        super.setOnCompletionListener { player ->
            completed()
            listener?.onCompletion(player)
        }
    }

    override fun setOnErrorListener(listener: MediaPlayer.OnErrorListener?) {
        super.setOnErrorListener { player, what, extra ->
            play.failed = true
            Log.i(TAG, "ad video: failed ($what, $extra)")
            if (listener != null) {
                main.post {
                    if (!activity.isFinishing && !activity.isDestroyed) {
                        listener.onError(player, what, extra)
                    }
                }
            }
            // Handled: no dialog of VideoView's own.
            true
        }
    }

    override fun getCurrentPosition(): Int {
        val at = super.getCurrentPosition()
        val length = super.getDuration()
        if (at > 0 && length > 0 && length - at <= LAST_MILLISECONDS) completed()
        return at
    }

    override fun onDetachedFromWindow() {
        // A recreated screen makes a new view, which is judged in its place.
        if (activity.isChangingConfigurations && !play.completed && !play.failed) {
            AdScreenWatch.forget(play)
        }
        super.onDetachedFromWindow()
    }

    private fun completed() {
        if (!play.completed) Log.i(TAG, "ad video: completed")
        play.completed = true
    }

    private companion object {
        const val LAST_MILLISECONDS = 1000
    }
}

/**
 * Watches the SDK's ad screen, from [reset] on. The facts go to Dart with
 * `closed`, and Dart decides whether the ad was watched
 * (app/lib/access/adivery_ads.dart).
 */
object AdScreenWatch : Application.ActivityLifecycleCallbacks {
    private var seen = false
    private var unknown = false
    private val plays = mutableListOf<VideoPlay>()

    fun reset() {
        seen = false
        unknown = false
        plays.clear()
    }

    fun forget(play: VideoPlay) {
        plays.remove(play)
    }

    /**
     * `unchecked`: the ad screen was not seen, or had a video view that is not
     * ours. `players`: videos on it. `completed`: those that completed without
     * an error.
     */
    fun facts(): Map<String, Any> = mapOf(
        "unchecked" to (!seen || unknown),
        "players" to plays.size,
        "completed" to plays.count { it.completed && !it.failed },
    )

    /**
     * Makes [activity]'s inflater build [WatchedVideoView]s. False if it has a
     * factory already, which cannot be replaced.
     */
    fun install(activity: Activity): Boolean {
        // The instance LayoutInflater.from(activity) gives the SDK too.
        val inflater = LayoutInflater.from(activity)
        if (inflater.factory != null) return false
        inflater.factory2 = object : LayoutInflater.Factory2 {
            override fun onCreateView(
                parent: View?,
                name: String,
                context: Context,
                attributes: AttributeSet,
            ): View? = onCreateView(name, context, attributes)

            override fun onCreateView(
                name: String,
                context: Context,
                attributes: AttributeSet,
            ): View? {
                if (name != "VideoView") return null
                val play = VideoPlay()
                plays.add(play)
                return WatchedVideoView(context, attributes, activity, play)
            }
        }
        return true
    }

    /** Runs inside `super.onCreate`, before the SDK sets any content. */
    override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) {
        if (activity !is AdActivity) return
        seen = true
        if (!install(activity)) unknown = true
    }

    /** The content is set by now, and nothing of it is drawn yet. */
    override fun onActivityResumed(activity: Activity) {
        if (activity is AdActivity && hasOtherVideo(activity.window.decorView)) {
            unknown = true
        }
    }

    private fun hasOtherVideo(view: View): Boolean =
        (view is VideoView && view !is WatchedVideoView) ||
            (view is ViewGroup &&
                (0 until view.childCount).any { hasOtherVideo(view.getChildAt(it)) })

    override fun onActivityStarted(activity: Activity) {}

    override fun onActivityPaused(activity: Activity) {}

    override fun onActivityStopped(activity: Activity) {}

    override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) {}

    override fun onActivityDestroyed(activity: Activity) {}
}
