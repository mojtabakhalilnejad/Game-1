package ir.gameone.game_app

import android.app.ActivityManager
import android.content.Context
import android.content.Intent
import android.hardware.display.DisplayManager
import android.os.Build
import android.os.Bundle
import android.os.Debug
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.os.SystemClock
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File

class MainActivity : FlutterActivity() {
    private val billing: StoreBilling = StoreBillingImpl()
    private var ads: StoreAds? = null
    private var resumed = false
    private var measuresColdStart = false
    private var activityWasPrompt = false
    private var firstFrameShown = false
    private val coldStartWaiters = mutableListOf<Pair<String, MethodChannel.Result>>()
    private var rateListener: DisplayManager.DisplayListener? = null
    private val refreshRates = mutableListOf<Float>()

    override fun onCreate(savedInstanceState: Bundle?) {
        // A cold start is measured only for a launcher tap: first activity of
        // the process and no restored state. If the activity does not follow
        // the application object at once, the process may have been started
        // earlier for something else, or the phone is very slow: the time is
        // kept but marked uncertain.
        measuresColdStart = !activityCreatedInProcess &&
            savedInstanceState == null &&
            intent?.action == Intent.ACTION_MAIN &&
            intent?.hasCategory(Intent.CATEGORY_LAUNCHER) == true
        activityWasPrompt =
            SystemClock.elapsedRealtime() - GameApplication.createdAt <= MAX_LAUNCH_GAP_MS
        activityCreatedInProcess = true
        coldStart = null
        super.onCreate(savedInstanceState)
    }

    override fun onFlutterUiDisplayed() {
        super.onFlutterUiDisplayed()
        if (measuresColdStart) {
            measuresColdStart = false
            coldStart = ColdStart(
                SystemClock.elapsedRealtime() - Process.getStartElapsedRealtime(),
                activityWasPrompt,
            )
        }
        firstFrameShown = true
        coldStartWaiters.forEach { (commit, result) -> result.success(coldStartReply(commit)) }
        coldStartWaiters.clear()
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        configureAds(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL)
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "storeName" -> result.success(billing.storeName())
                    // Private and left out of Android's cloud backup and device
                    // transfer. The Dart side creates it when it first saves.
                    "saveDirectory" -> result.success(File(noBackupFilesDir, "saves").absolutePath)
                    "isSdkLinked" -> result.success(billing.isSdkLinked())
                    "coldStart" -> {
                        val commit = call.argument<String>("commit").orEmpty()
                        if (firstFrameShown) {
                            result.success(coldStartReply(commit))
                        } else {
                            coldStartWaiters.add(commit to result)
                        }
                    }
                    "totalPssKb" -> {
                        val info = Debug.MemoryInfo()
                        Debug.getMemoryInfo(info)
                        result.success(info.totalPss)
                    }
                    "deviceInfo" -> result.success(deviceInfo())
                    "startRefreshRateWatch" -> {
                        startRefreshRateWatch()
                        result.success(null)
                    }
                    "stopRefreshRateWatch" -> result.success(stopRefreshRateWatch())
                    else -> result.notImplemented()
                }
            }
    }

    private fun configureAds(flutterEngine: FlutterEngine) {
        val channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, ADS_CHANNEL)
        val provider: StoreAds = StoreAdsImpl { method, arguments ->
            channel.invokeMethod(method, arguments)
        }
        ads?.destroy()
        ads = provider
        channel.setMethodCallHandler { call, result ->
            val attempt = call.argument<Int>("attempt")
            if (attempt == null) {
                result.success(false)
                return@setMethodCallHandler
            }
            when (call.method) {
                "load" -> result.success(
                    if (provider.spent) "spent" else provider.load(this, attempt),
                )
                // Never over another app: only while this one is in front.
                "show" -> result.success(resumed && provider.show(attempt))
                "cancel" -> {
                    provider.cancel(attempt)
                    result.success(true)
                }
                else -> result.notImplemented()
            }
        }
    }

    override fun onPostResume() {
        super.onPostResume()
        resumed = true
    }

    override fun onPause() {
        resumed = false
        super.onPause()
    }

    /**
     * This launch plus the recorded attempts of [commit], oldest first. This
     * launch is stored once. Attempts of another commit are dropped, and
     * nothing is stored when the commit is unknown (empty).
     */
    private fun coldStartReply(commit: String): Map<String, Any?> {
        val current = coldStart
        var entries = emptyList<String>()
        if (commit.isNotEmpty()) {
            val prefs = getSharedPreferences("cold_starts", Context.MODE_PRIVATE)
            if (prefs.getString("commit", null) == commit) {
                entries = prefs.getString("entries", null).orEmpty()
                    .split(",")
                    .filter { it.isNotEmpty() }
            }
            if (current != null && !current.stored) {
                current.stored = true
                entries = (entries + "${current.ms}:${current.certain}").takeLast(KEPT_STARTS)
                // commit(), not apply(): the tester force stops the app soon after.
                prefs.edit()
                    .putString("commit", commit)
                    .putString("entries", entries.joinToString(","))
                    .commit()
            }
        }
        return mapOf(
            "status" to when {
                current == null -> "notCold"
                current.certain -> "measured"
                else -> "uncertain"
            },
            "ms" to current?.ms,
            "recent" to entries.map {
                val (ms, certain) = it.split(":")
                mapOf("ms" to ms.toLong(), "certain" to certain.toBoolean())
            },
        )
    }

    override fun onDestroy() {
        stopRefreshRateWatch()
        ads?.destroy()
        ads = null
        super.onDestroy()
    }

    private val displayManager: DisplayManager
        get() = getSystemService(Context.DISPLAY_SERVICE) as DisplayManager

    @Suppress("DEPRECATION")
    private fun currentRefreshRate(): Float = windowManager.defaultDisplay.refreshRate

    /** Notes the rate now and after every change of the display, until stopped. */
    private fun startRefreshRateWatch() {
        stopRefreshRateWatch()
        refreshRates.add(currentRefreshRate())
        val listener = object : DisplayManager.DisplayListener {
            override fun onDisplayAdded(displayId: Int) {}

            override fun onDisplayRemoved(displayId: Int) {}

            override fun onDisplayChanged(displayId: Int) {
                refreshRates.add(currentRefreshRate())
            }
        }
        displayManager.registerDisplayListener(listener, Handler(Looper.getMainLooper()))
        rateListener = listener
    }

    /** The rates seen since the start, or none if no watch was running. */
    private fun stopRefreshRateWatch(): List<Double> {
        val listener = rateListener ?: return emptyList()
        rateListener = null
        displayManager.unregisterDisplayListener(listener)
        refreshRates.add(currentRefreshRate())
        val seen = refreshRates.map { it.toDouble() }
        refreshRates.clear()
        return seen
    }

    /** A heuristic: known marks of the Android emulator and Genymotion. */
    private fun isEmulator(): Boolean =
        Build.HARDWARE == "goldfish" ||
            Build.HARDWARE == "ranchu" ||
            Build.FINGERPRINT.startsWith("generic") ||
            Build.MODEL.contains("Emulator") ||
            Build.MODEL.contains("Android SDK built for") ||
            Build.MANUFACTURER.contains("Genymotion") ||
            Build.PRODUCT.startsWith("sdk") ||
            Build.PRODUCT.contains("vbox86")

    private fun deviceInfo(): Map<String, Any> {
        val memory = ActivityManager.MemoryInfo()
        (getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager).getMemoryInfo(memory)
        return mapOf(
            "model" to "${Build.MANUFACTURER} ${Build.MODEL}",
            "androidVersion" to "${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})",
            "sdkInt" to Build.VERSION.SDK_INT,
            "osBuild" to Build.DISPLAY,
            "abi" to Build.SUPPORTED_ABIS.firstOrNull().orEmpty(),
            "isEmulator" to isEmulator(),
            "totalMemoryBytes" to memory.totalMem,
        )
    }

    private companion object {
        const val CHANNEL = "ir.gameone.game_app/platform"
        const val ADS_CHANNEL = "ir.gameone.game_app/ads"
        const val MAX_LAUNCH_GAP_MS = 1000L
        const val KEPT_STARTS = 5
        var activityCreatedInProcess = false
        var coldStart: ColdStart? = null
    }

    private class ColdStart(val ms: Long, val certain: Boolean) {
        var stored = false
    }
}
