package ir.gameone.game_app

/**
 * One ad asked to show: whose it is, its screen and the closes heard for it.
 * Plain Kotlin, tested on the JVM (src/testAdtest).
 *
 * The SDK looks the listener up by placement, so a late or repeated close of an
 * earlier ad reaches the listener of this one and cannot be told apart. So
 * every close is collected until [SETTLE_MILLISECONDS] after the screen made
 * for this show is finished, and decided once: rewarded only if all of them
 * say so. The SDK reports a close just before it finishes the screen, through
 * a few turns of the main thread; a second is ample for those.
 *
 * What stays impossible to tell: if the genuine close is never delivered, or
 * only after the decision, an earlier ad's `true` stands for it (the videos of
 * this screen must still have completed). While this is [open] no new ad is
 * loaded; with no finished screen or no close that lasts until the app restarts.
 *
 * [owner] is the listener that may report a close. [later] runs on the main
 * thread after a delay.
 */
class AdShow(
    private val owner: Any,
    private val later: (Long, () -> Unit) -> Unit,
    private val decided: (rewarded: Boolean) -> Unit,
) {
    var open = true
        private set
    var screen: Any? = null
        private set
    private var finished = false
    private var closes = 0
    private var rewarded = true
    private var settling: Any? = null

    /** A screen recreated for a new configuration replaces the one before. */
    fun created(screen: Any) {
        this.screen = screen
        finished = false
        settling = null
    }

    /** [screen] is pausing or gone; [finishing] if it will not come back. */
    fun ending(screen: Any, finishing: Boolean) {
        if (screen !== this.screen || !finishing) return
        finished = true
        settle()
    }

    fun close(from: Any, rewarded: Boolean) {
        if (!open || from !== owner) return
        // Before there is a screen it cannot be this ad's: it can only veto.
        if (screen == null && rewarded) return
        closes++
        this.rewarded = this.rewarded && rewarded
        settle()
    }

    private fun settle() {
        if (!open || !finished || closes == 0 || settling != null) return
        val mine = Any()
        settling = mine
        later(SETTLE_MILLISECONDS) {
            if (open && settling === mine) {
                open = false
                decided(rewarded)
            }
        }
    }

    companion object {
        const val SETTLE_MILLISECONDS = 1000L
    }
}
