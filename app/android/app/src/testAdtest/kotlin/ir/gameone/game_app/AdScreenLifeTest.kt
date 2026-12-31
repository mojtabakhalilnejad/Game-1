package ir.gameone.game_app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AdScreenLifeTest {
    private val life = AdScreenLife()
    private val older = Any()
    private val screen = Any()
    private var accepted = 0
    private val accept: () -> Unit = { accepted++ }

    @Test
    fun finishedBeforeTheClose() {
        life.created(screen)
        life.ending(screen, true)
        life.whenFinished(accept)
        assertEquals(1, accepted)
        assertFalse(life.abandon(accept))
    }

    @Test
    fun finishedAfterTheCloseCountsOnce() {
        life.created(screen)
        life.whenFinished(accept)
        assertEquals(0, accepted)
        life.ending(screen, true)
        life.ending(screen, true)
        assertEquals(1, accepted)
    }

    @Test
    fun aCloseWhileANewerScreenIsInFront() {
        life.created(older)
        life.created(screen)
        life.ending(older, true)
        life.whenFinished(accept)
        assertEquals(0, accepted)
        assertTrue(life.abandon(accept))
        life.ending(screen, true)
        assertEquals(0, accepted)
    }

    @Test
    fun aScreenThatIsNeverFinished() {
        life.created(screen)
        // Behind another app, or recreated: it comes back.
        life.ending(screen, false)
        life.whenFinished(accept)
        assertEquals(0, accepted)
        assertTrue(life.abandon(accept))
    }

    @Test
    fun noScreen() {
        life.whenFinished(accept)
        life.ending(screen, true)
        assertEquals(0, accepted)
    }

    @Test
    fun theNextShowStartsAgain() {
        life.created(screen)
        life.ending(screen, true)
        life.reset()
        life.whenFinished(accept)
        assertEquals(0, accepted)
        // The screen of the show before does not end this one.
        life.ending(screen, true)
        assertEquals(0, accepted)
    }

    @Test
    fun aRecreatedScreenIsNotTheFinishedOne() {
        life.created(older)
        life.ending(older, true)
        life.created(screen)
        life.whenFinished(accept)
        assertEquals(0, accepted)
    }
}
