package ir.gameone.game_app

import android.app.Activity

/**
 * The only seam between the app and an ad SDK (ADR 0004). Each flavor source
 * set holds one `StoreAdsImpl`, made with the function that sends an event to
 * Dart. bazaar, myket and adtest have an SDK, mock has none. All calls are on the
 * main thread.
 *
 * An attempt is one rewarded ad, numbered by Dart. The events are `loaded`,
 * `shown`, `closed` (with `rewarded`) and `error` (with `reason`), each with
 * the `attempt` it belongs to.
 */
interface StoreAds {
    /** True once no further ad can be shown in this process. */
    val spent: Boolean get() = false

    /** Fetches an ad for this attempt; false if there is no provider. */
    fun load(activity: Activity, attempt: Int): Boolean

    /** Shows it, only if this attempt is the current one and its ad is loaded. */
    fun show(attempt: Int): Boolean

    /** Forgets the attempt: nothing of it is reported or shown any more. */
    fun cancel(attempt: Int)

    /** The activity is going away. */
    fun destroy()
}
