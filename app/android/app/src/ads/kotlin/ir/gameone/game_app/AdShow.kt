package ir.gameone.game_app

/**
 * The one ad a process asks to show: whose it is, its screen and the closes
 * heard for it. Plain Kotlin, tested on the JVM (src/testAdtest).
 *
 * No ad was shown earlier in this process ([OneShow]), so every close heard is
 * this ad's. The SDK may still report it more than once, and differently. So
 * every close is collected until [SETTLE_MILLISECONDS] after the screen made
 * for the show is finished, and decided once: rewarded only if all of them say
 * so. The SDK reports a close just before it finishes the screen, through a few
 * turns of the main thread; a second is ample for those. With no close or no
 * finished screen nothing is decided, and nothing unlocks.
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

/**
 * At most one ad is asked to show in a process: the SDK hands events to the
 * newest listener of the placement, so a second ad could not be told from the
 * first. Only the app starting again allows another.
 */
class OneShow {
    var current: AdShow? = null
        private set

    val spent: Boolean get() = current != null

    /** False, and nothing changes, if an ad was asked to show before. */
    fun begin(show: AdShow): Boolean {
        if (spent) return false
        current = show
        return true
    }
}
