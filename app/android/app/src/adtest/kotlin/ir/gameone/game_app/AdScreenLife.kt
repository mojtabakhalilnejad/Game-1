package ir.gameone.game_app

/**
 * Whether the ad screen made after our `show` is finished. A `closed` counts
 * only then: an earlier ad's close may come while a newer screen is in front.
 * A screen recreated for a new configuration replaces the one before. Plain
 * Kotlin, tested on the JVM (src/testAdtest).
 */
class AdScreenLife {
    var current: Any? = null
        private set
    private var finished = false
    private var waiting: (() -> Unit)? = null

    fun reset() {
        current = null
        finished = false
        waiting = null
    }

    fun created(screen: Any) {
        current = screen
        finished = false
    }

    /** [screen] is pausing or gone; [finishing] if it will not come back. */
    fun ending(screen: Any, finishing: Boolean) {
        if (screen !== current || !finishing) return
        finished = true
        val then = waiting
        waiting = null
        then?.invoke()
    }

    /** Runs [then] now if the screen is finished, else when it is. */
    fun whenFinished(then: () -> Unit) {
        if (finished) then() else waiting = then
    }

    /** True if [then] was still waiting, and now never runs. */
    fun abandon(then: () -> Unit): Boolean {
        if (waiting !== then) return false
        waiting = null
        return true
    }
}
