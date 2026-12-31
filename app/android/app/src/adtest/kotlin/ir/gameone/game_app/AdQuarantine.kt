package ir.gameone.game_app

/**
 * Whether an ad that was asked to show may still be on screen, or still come.
 * The SDK is one per process and hands an ad's events to whichever listener is
 * newest, so while this is [active] no new ad is loaded. Only the close of an
 * ad that was on screen ends it; otherwise the process does. Plain Kotlin,
 * tested on the JVM (src/testAdtest).
 */
class AdQuarantine {
    var active = false
        private set
    private var onScreen = false

    fun showAsked() {
        active = true
        onScreen = false
    }

    fun screenSeen() {
        onScreen = true
    }

    fun closed() {
        if (onScreen) active = false
    }
}
