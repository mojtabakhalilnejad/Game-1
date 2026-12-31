package ir.gameone.game_app

import android.app.Activity
import android.app.Application
import android.content.Context
import android.media.MediaPlayer
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import android.view.KeyEvent
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
import android.util.AttributeSet
import android.util.Log
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.VideoView
import com.adivery.sdk.networks.adivery.AdActivity
import java.io.File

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
 * - It opens the video while its download may still run, so a local file is
 *   opened only once [FileWait] finds it complete. Meanwhile `VideoView` has no
 *   video: position 0 and duration -1, which the SDK's progress check reads as
 *   nothing played (no completion, no countdown). The screen is black, with the
 *   SDK's own controls. Its close button may be hidden, so Back gives up. Giving
 *   up, there or after the limit, is told to the SDK as a video that failed.
 */
class WatchedVideoView(
    context: Context,
    attributes: AttributeSet?,
    private val activity: Activity,
    val play: VideoPlay,
) : VideoView(context, attributes) {
    private val main = Handler(Looper.getMainLooper())
    private var errorListener: MediaPlayer.OnErrorListener? = null

    /** False only for the probe of the posted error listener. */
    var waitsForFiles = true

    /** Set while a file is waited for. */
    private var held: Thread? = null
    private var onBack: Any? = null

    override fun setVideoURI(uri: Uri, headers: Map<String, String>?) {
        stopWaiting()
        val path = if (uri.scheme == null || uri.scheme == "file") uri.path else null
        if (path == null) {
            super.setVideoURI(uri, headers)
            return
        }
        val file = File(path)
        Log.i(TAG, "ad video: file at open: ${describe(file)}")
        if (!waitsForFiles) {
            super.setVideoURI(uri, headers)
            return
        }
        val startedAt = SystemClock.elapsedRealtime()
        val wait = FileWait(file, startedAt, ::readable)
        val thread = object : Thread("ad-video-wait") {
            override fun run() {
                var state = wait.check(SystemClock.elapsedRealtime())
                while (state == FileWait.State.WAIT && !isInterrupted) {
                    try {
                        sleep(POLL_MILLISECONDS)
                    } catch (stopped: InterruptedException) {
                        return
                    }
                    state = wait.check(SystemClock.elapsedRealtime())
                }
                val waiting = this
                main.post {
                    if (held !== waiting || activity.isFinishing || activity.isDestroyed) {
                        return@post
                    }
                    stopWaiting()
                    val after = SystemClock.elapsedRealtime() - startedAt
                    if (state == FileWait.State.READY) {
                        Log.i(TAG, "ad video: file ready after $after ms, ${describe(file)}")
                        open(uri, headers)
                    } else {
                        Log.i(TAG, "ad video: file never ready after $after ms, ${describe(file)}")
                        giveUp()
                    }
                }
            }
        }
        held = thread
        listenForBack()
        requestFocus()
        thread.start()
    }

    private fun open(uri: Uri, headers: Map<String, String>?) = super.setVideoURI(uri, headers)

    private fun readable(file: File): Boolean {
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(file.path)
            val length = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)
            (length?.toLongOrNull() ?: 0) > 0
        } catch (error: RuntimeException) {
            false
        } finally {
            retriever.release()
        }
    }

    /** The video counts as failed, and the SDK goes on as for any such video. */
    private fun giveUp() {
        play.failed = true
        Log.i(TAG, "ad video: failed (not ready)")
        val listener = errorListener
        if (listener == null) {
            activity.finish()
            return
        }
        // A player of its own: VideoView has none while the file is held.
        val player = MediaPlayer()
        try {
            listener.onError(player, MediaPlayer.MEDIA_ERROR_UNKNOWN, 0)
        } finally {
            player.release()
        }
    }

    private fun leave() {
        if (held == null) return
        stopWaiting()
        Log.i(TAG, "ad video: left before the file was ready")
        giveUp()
    }

    private fun stopWaiting() {
        held?.interrupt()
        held = null
        if (Build.VERSION.SDK_INT >= 33) {
            (onBack as OnBackInvokedCallback?)?.let {
                activity.onBackInvokedDispatcher.unregisterOnBackInvokedCallback(it)
            }
        }
        onBack = null
    }

    /** Back as a callback; [onKeyUp] has it as a key. */
    private fun listenForBack() {
        if (Build.VERSION.SDK_INT >= 33) {
            val callback = OnBackInvokedCallback { leave() }
            activity.onBackInvokedDispatcher.registerOnBackInvokedCallback(
                OnBackInvokedDispatcher.PRIORITY_OVERLAY,
                callback,
            )
            onBack = callback
        }
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        if (keyCode == KeyEvent.KEYCODE_BACK && held != null) return true
        return super.onKeyDown(keyCode, event)
    }

    override fun onKeyUp(keyCode: Int, event: KeyEvent): Boolean {
        if (keyCode == KeyEvent.KEYCODE_BACK && held != null) {
            leave()
            return true
        }
        return super.onKeyUp(keyCode, event)
    }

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
        errorListener = listener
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
        stopWaiting()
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
        const val POLL_MILLISECONDS = 250L
    }
}

/**
 * Watches the SDK's ad screen, from [reset] on. The facts go to Dart with
 * `closed`, and Dart decides whether the ad was watched
 * (app/lib/access/adivery_ads.dart).
 */
object AdScreenWatch : Application.ActivityLifecycleCallbacks {
    /** Here, as it lives as long as the process. */
    val quarantine = AdQuarantine()

    /** Told when the ad screen is in front. */
    var onScreen: (() -> Unit)? = null
    private var seen = false
    private var unknown = false
    private val plays = mutableListOf<VideoPlay>()
    private val life = AdScreenLife()
    private val main = Handler(Looper.getMainLooper())

    fun reset() {
        life.reset()
        seen = false
        unknown = false
        plays.clear()
    }

    /**
     * Runs [then] once the ad screen made after [reset] is finished: now, or
     * within [FINISH_MILLISECONDS]. Otherwise [otherwise]: the close was not
     * that screen's. The SDK reports a close before it finishes its screen.
     */
    fun whenScreenFinished(then: () -> Unit, otherwise: () -> Unit) {
        life.current?.let { screen ->
            val activity = screen as Activity
            life.ending(activity, activity.isFinishing || activity.isDestroyed)
        }
        life.whenFinished(then)
        main.postDelayed({ if (life.abandon(then)) otherwise() }, FINISH_MILLISECONDS)
    }

    private const val FINISH_MILLISECONDS = 3000L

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
    fun install(activity: Activity, waitsForFiles: Boolean = true): Boolean {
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
                    .also { it.waitsForFiles = waitsForFiles }
            }
        }
        return true
    }

    /** Runs inside `super.onCreate`, before the SDK sets any content. */
    override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) {
        if (activity !is AdActivity) return
        seen = true
        life.created(activity)
        if (!install(activity)) unknown = true
    }

    /** The content is set by now, and nothing of it is drawn yet. */
    override fun onActivityResumed(activity: Activity) {
        if (activity !is AdActivity) return
        if (hasOtherVideo(activity.window.decorView)) unknown = true
        quarantine.screenSeen()
        onScreen?.invoke()
    }

    private fun hasOtherVideo(view: View): Boolean =
        (view is VideoView && view !is WatchedVideoView) ||
            (view is ViewGroup &&
                (0 until view.childCount).any { hasOtherVideo(view.getChildAt(it)) })

    override fun onActivityStarted(activity: Activity) {}

    override fun onActivityPaused(activity: Activity) {
        life.ending(activity, activity.isFinishing)
    }

    override fun onActivityStopped(activity: Activity) {}

    override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) {}

    override fun onActivityDestroyed(activity: Activity) {
        life.ending(activity, activity.isFinishing)
    }
}
