package ir.gameone.game_app

import android.app.Activity
import android.content.pm.ApplicationInfo
import android.os.Handler
import android.os.Looper
import android.util.Log
import com.adivery.sdk.Adivery
import com.adivery.sdk.AdiveryListener

/**
 * Adivery's rewarded ad, SDK 4.10.1, with the build's ids ([AdIds]). No user id
 * is set. With the placeholder ids nothing of the SDK runs.
 *
 * Nothing of the SDK runs before the first [load]. What the SDK does there, as
 * read in its code:
 * - `prepareRewardedAd` does nothing when the placement already has a loader,
 *   and a listener hears of a load only when one happens. So an ad that is
 *   already there is reported from [load] itself.
 * - It fetches the next ad by itself after one is closed, and tries again after
 *   a failure (pauses grow to 20 s). There is no public switch for that. Events that come with no
 *   current attempt are dropped here.
 * - One listener per placement, looked up when an event happens: a new attempt
 *   replaces it and then hears the events of older ads too, under its own
 *   number. So once an ad was asked to show, nothing is loaded or shown again
 *   in this process ([OneShow]). A load that failed before may be repeated.
 * - A video that fails may bring no "shown" of the SDK's, so the ad screen
 *   coming to the front is reported as `shown` too.
 * - `log` is called only for a failed load or show of an ad, and does not say
 *   which.
 * - A rewarded ad counts as loaded while its video is still downloading, and
 *   its web page decides `isRewarded` whether or not the video played. See
 *   [WatchedVideoView] and [AdScreenWatch].
 */
class StoreAdsImpl(private val send: (String, Map<String, Any>) -> Unit) : StoreAds {
    private val main = Handler(Looper.getMainLooper())
    private var attempt: Int? = null
    private var loaded = false
    private var asked = false

    /** The one registered for [attempt], the owner of its show. */
    private var listener: Listener? = null

    override val spent: Boolean get() = AdScreenWatch.spent

    override fun load(activity: Activity, attempt: Int): Boolean {
        if (!AdIds.usable) return false
        if (activity.isFinishing || activity.isDestroyed) return false
        if (spent) return false
        // The application, never the activity: the SDK keeps what it is given.
        val application = activity.application
        try {
            if (!configured) {
                // The line tool/emulator_adtest.py looks for.
                Log.i(TAG, "configuring the ad SDK")
                val flags = application.applicationInfo.flags
                Adivery.setLoggingEnabled(flags and ApplicationInfo.FLAG_DEBUGGABLE != 0)
                Adivery.configure(application, AdIds.APP)
                application.registerActivityLifecycleCallbacks(AdScreenWatch)
                configured = true
            }
            this.attempt = attempt
            loaded = false
            asked = false
            owner = this
            val added = Listener(attempt)
            listener = added
            Adivery.addPlacementListener(AdIds.REWARDED, added)
            Adivery.prepareRewardedAd(application, AdIds.REWARDED)
            if (Adivery.isLoaded(AdIds.REWARDED)) main.post { reportLoaded(attempt) }
        } catch (error: Exception) {
            Log.w(TAG, "the ad SDK failed to start a load", error)
            forget()
            return false
        }
        return true
    }

    override fun show(attempt: Int): Boolean {
        if (this.attempt != attempt || !loaded || asked) return false
        if (spent || !Adivery.isLoaded(AdIds.REWARDED)) return false
        val owner = listener ?: return false
        val one = AdShow(owner, { delay, block -> main.postDelayed(block, delay) }) {
            closed(attempt, it)
        }
        if (!AdScreenWatch.begin(one)) return false
        asked = true
        AdScreenWatch.onScreen = {
            main.post { if (this.attempt == attempt) send("shown", mapOf("attempt" to attempt)) }
        }
        Adivery.showAd(AdIds.REWARDED)
        return true
    }

    override fun cancel(attempt: Int) {
        if (this.attempt == attempt) forget()
    }

    override fun destroy() {
        forget()
    }

    private fun forget() {
        attempt = null
        // Not the listener of a newer activity, and not while an asked ad's close
        // is still to be heard.
        if (configured && owner === this && !AdScreenWatch.held) {
            Adivery.removePlacementListener(AdIds.REWARDED)
            owner = null
        }
    }

    /** The decided close of the ad that attempt [of] showed. */
    private fun closed(of: Int, rewarded: Boolean) {
        // Not for an activity that is gone: the show is over all the same.
        if (attempt != of) return
        forget()
        val facts = AdScreenWatch.facts()
        Log.i(TAG, "ad closed: rewarded=$rewarded $facts")
        send("closed", mapOf("attempt" to of, "rewarded" to rewarded) + facts)
    }

    private fun reportLoaded(of: Int) {
        if (attempt != of || loaded) return
        loaded = true
        send("loaded", mapOf("attempt" to of))
    }

    /** Posts [event] for attempt [of], if it is still the current one then. */
    private fun later(placement: String, of: Int, event: () -> Unit) {
        if (placement != AdIds.REWARDED) return
        main.post { if (attempt == of) event() }
    }

    private inner class Listener(private val of: Int) : AdiveryListener() {
        override fun onRewardedAdLoaded(placementId: String) =
            later(placementId, of) { reportLoaded(of) }

        override fun onRewardedAdShown(placementId: String) =
            later(placementId, of) { send("shown", mapOf("attempt" to of)) }

        override fun onRewardedAdClosed(placementId: String, isRewarded: Boolean) {
            if (placementId != AdIds.REWARDED) return
            main.post { AdScreenWatch.close(this@Listener, isRewarded) }
        }

        override fun log(placementId: String, reason: String) =
            later(placementId, of) {
                // After `show`, the ad may still open: keep listening.
                if (!asked) forget()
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
