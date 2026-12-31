package ir.gameone.game_app

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AdQuarantineTest {
    private val quarantine = AdQuarantine()

    @Test
    fun nothingAsked() {
        assertFalse(quarantine.active)
        quarantine.screenSeen()
        quarantine.closed()
        assertFalse(quarantine.active)
    }

    @Test
    fun anAskedAdStaysUntilItWasSeenAndClosed() {
        quarantine.showAsked()
        assertTrue(quarantine.active)
        quarantine.closed()
        assertTrue("closed without the ad on screen", quarantine.active)
        quarantine.screenSeen()
        assertTrue(quarantine.active)
        quarantine.closed()
        assertFalse(quarantine.active)
    }

    @Test
    fun anEarlierScreenDoesNotCountForTheNextAd() {
        quarantine.showAsked()
        quarantine.screenSeen()
        quarantine.closed()
        quarantine.screenSeen()
        quarantine.showAsked()
        quarantine.closed()
        assertTrue(quarantine.active)
    }
}
