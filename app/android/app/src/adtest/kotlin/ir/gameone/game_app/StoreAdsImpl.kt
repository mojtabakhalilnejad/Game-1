package ir.gameone.game_app

import android.app.Activity
import android.content.pm.ApplicationInfo
import android.os.Handler
import android.os.Looper
import android.util.Log
import com.adivery.sdk.Adivery
import com.adivery.sdk.AdiveryListener

/**
 * Adivery's rewarded ad, SDK 4.10.1, with its test ids. No user id is set.
 *
 * Nothing of the SDK runs before the first [load]. What the SDK does there, as
 * read in its code:
 * - `prepareRewardedAd` does nothing when the placement already has a loader,
 *   and a listener hears of a load only when one happens. So an ad that is
 *   already there is reported from [load] itself.
 * - It fetches the next ad by itself after one is closed, and tries again after
 *   a failure (pauses grow to 20 s). There is no public switch for that. Events that come with no
 *   current attempt are dropped here.
 * - One placement listener per placement: a new attempt replaces the old one,
 *   and each listener carries the number of its own attempt.
 * - `log` is called only for a failed load or show of an ad.
 */
class StoreAdsImpl(private val send: (String, Map<String, Any>) -> Unit) : StoreAds {
    private val main = Handler(Looper.getMainLooper())
    private var attempt: Int? = null
    private var loaded = false
    private var asked = false

    override fun load(activity: Activity, attempt: Int): Boolean {
        if (activity.isFinishing || activity.isDestroyed) return false
        // The application, never the activity: the SDK keeps what it is given.
        val application = activity.application
        try {
            if (!configured) {
                // The line tool/emulator_adtest.py looks for.
                Log.i(TAG, "configuring the ad SDK")
                val flags = application.applicationInfo.flags
                Adivery.setLoggingEnabled(flags and ApplicationInfo.FLAG_DEBUGGABLE != 0)
                Adivery.configure(application, AdTestIds.APP)
                configured = true
            }
            this.attempt = attempt
            loaded = false
            asked = false
            owner = this
            Adivery.addPlacementListener(AdTestIds.REWARDED, Listener(attempt))
            Adivery.prepareRewardedAd(application, AdTestIds.REWARDED)
            if (Adivery.isLoaded(AdTestIds.REWARDED)) main.post { reportLoaded(attempt) }
        } catch (error: Exception) {
            Log.w(TAG, "the ad SDK failed to start a load", error)
            forget()
            return false
        }
        return true
    }

    override fun show(attempt: Int): Boolean {
        if (this.attempt != attempt || !loaded || asked) return false
        if (!Adivery.isLoaded(AdTestIds.REWARDED)) return false
        asked = true
        Adivery.showAd(AdTestIds.REWARDED)
        return true
    }

    override fun cancel(attempt: Int) {
        if (this.attempt == attempt) forget()
    }

    override fun destroy() {
        forget()
        main.removeCallbacksAndMessages(null)
    }

    private fun forget() {
        attempt = null
        // Not the listener of a newer activity.
        if (configured && owner === this) {
            Adivery.removePlacementListener(AdTestIds.REWARDED)
            owner = null
        }
    }

    private fun reportLoaded(of: Int) {
        if (attempt != of || loaded) return
        loaded = true
        send("loaded", mapOf("attempt" to of))
    }

    /** Posts [event] for attempt [of], if it is still the current one then. */
    private fun later(placement: String, of: Int, event: () -> Unit) {
        if (placement != AdTestIds.REWARDED) return
        main.post { if (attempt == of) event() }
    }

    private inner class Listener(private val of: Int) : AdiveryListener() {
        override fun onRewardedAdLoaded(placementId: String) =
            later(placementId, of) { reportLoaded(of) }

        override fun onRewardedAdShown(placementId: String) =
            later(placementId, of) { send("shown", mapOf("attempt" to of)) }

        override fun onRewardedAdClosed(placementId: String, isRewarded: Boolean) =
            later(placementId, of) {
                forget()
                send("closed", mapOf("attempt" to of, "rewarded" to isRewarded))
            }

        override fun log(placementId: String, reason: String) =
            later(placementId, of) {
                forget()
                send("error", mapOf("attempt" to of, "reason" to reason))
            }
    }

    private companion object {
        const val TAG = "GameAds"

        /** The SDK is one per process. */
        var configured = false
        var owner: StoreAdsImpl? = null
    }
}
