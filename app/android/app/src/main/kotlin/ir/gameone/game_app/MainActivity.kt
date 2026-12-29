package ir.gameone.game_app

import android.app.ActivityManager
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.os.Debug
import android.os.Process
import android.os.SystemClock
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private val billing: StoreBilling = StoreBillingImpl()
    private var measuresColdStart = false
    private var firstFrameShown = false
    private val coldStartWaiters = mutableListOf<MethodChannel.Result>()

    override fun onCreate(savedInstanceState: Bundle?) {
        // A cold start is measured only when this launcher tap created the
        // process: first activity, no restored state, and the activity follows
        // the application object at once (not a process started earlier for
        // something else).
        measuresColdStart = !activityCreatedInProcess &&
            savedInstanceState == null &&
            intent?.action == Intent.ACTION_MAIN &&
            intent?.hasCategory(Intent.CATEGORY_LAUNCHER) == true &&
            SystemClock.elapsedRealtime() - GameApplication.createdAt <= MAX_LAUNCH_GAP_MS
        activityCreatedInProcess = true
        coldStartMs = null
        super.onCreate(savedInstanceState)
    }

    override fun onFlutterUiDisplayed() {
        super.onFlutterUiDisplayed()
        if (measuresColdStart) {
            measuresColdStart = false
            coldStartMs = SystemClock.elapsedRealtime() - Process.getStartElapsedRealtime()
        }
        firstFrameShown = true
        coldStartWaiters.forEach { it.success(coldStartMs) }
        coldStartWaiters.clear()
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL)
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "storeName" -> result.success(billing.storeName())
                    "isSdkLinked" -> result.success(billing.isSdkLinked())
                    "coldStartMs" ->
                        if (firstFrameShown) {
                            result.success(coldStartMs)
                        } else {
                            coldStartWaiters.add(result)
                        }
                    "totalPssKb" -> {
                        val info = Debug.MemoryInfo()
                        Debug.getMemoryInfo(info)
                        result.success(info.totalPss)
                    }
                    "deviceInfo" -> result.success(deviceInfo())
                    else -> result.notImplemented()
                }
            }
    }

    private fun deviceInfo(): Map<String, Any> {
        val memory = ActivityManager.MemoryInfo()
        (getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager).getMemoryInfo(memory)
        @Suppress("DEPRECATION")
        val refreshRate = windowManager.defaultDisplay.refreshRate
        return mapOf(
            "model" to "${Build.MANUFACTURER} ${Build.MODEL}",
            "androidVersion" to "${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})",
            "osBuild" to Build.DISPLAY,
            "totalMemoryBytes" to memory.totalMem,
            "refreshRate" to refreshRate.toDouble(),
        )
    }

    private companion object {
        const val CHANNEL = "ir.gameone.game_app/platform"
        const val MAX_LAUNCH_GAP_MS = 1000L
        var activityCreatedInProcess = false
        var coldStartMs: Long? = null
    }
}
