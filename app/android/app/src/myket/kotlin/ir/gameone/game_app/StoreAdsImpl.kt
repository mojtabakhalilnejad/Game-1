package ir.gameone.game_app

import android.app.Activity

/** No ad SDK: every attempt is unavailable. */
class StoreAdsImpl(@Suppress("UNUSED_PARAMETER") send: (String, Map<String, Any>) -> Unit) : StoreAds {
    override fun load(activity: Activity, attempt: Int) = false

    override fun show(attempt: Int) = false

    override fun cancel(attempt: Int) = Unit

    override fun destroy() = Unit
}
