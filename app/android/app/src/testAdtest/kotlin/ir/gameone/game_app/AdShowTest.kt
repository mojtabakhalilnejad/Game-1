package ir.gameone.game_app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AdShowTest {
    private var now = 0L
    private val due = mutableListOf<Pair<Long, () -> Unit>>()
    private val results = mutableListOf<Boolean>()
    private val owner = Any()
    private val screen = Any()
    private val show = AdShow(owner, { delay, block -> due.add(now + delay to block) }) {
        results.add(it)
    }

    private fun pass(milliseconds: Long) {
        now += milliseconds
        val ready = due.filter { it.first <= now }
        due.removeAll(ready)
        ready.forEach { it.second() }
    }

    private fun finish() = show.ending(screen, true)

    @Test
    fun decidedOnceASettleTimeAfterTheScreen() {
        show.created(screen)
        show.close(owner, true)
        pass(60_000)
        assertTrue(show.open)
        finish()
        pass(999)
        assertEquals(emptyList<Boolean>(), results)
        pass(1)
        assertEquals(listOf(true), results)
        assertFalse(show.open)
    }

    @Test
    fun staleTrueThenAScreenThatEndsFastThenTheGenuineFalse() {
        show.created(screen)
        show.close(owner, true)
        finish()
        pass(500)
        show.close(owner, false)
        pass(500)
        assertEquals(listOf(false), results)
    }

    @Test
    fun staleFalseThenTheGenuineTrue() {
        show.created(screen)
        show.close(owner, false)
        show.close(owner, true)
        finish()
        pass(1000)
        assertEquals(listOf(false), results)
    }

    @Test
    fun aRepeatedTrueIsOneReward() {
        show.created(screen)
        show.close(owner, true)
        show.close(owner, true)
        finish()
        finish()
        show.close(owner, true)
        pass(5000)
        assertEquals(listOf(true), results)
    }

    @Test
    fun anOtherListenerChangesNothing() {
        show.created(screen)
        show.close(Any(), true)
        finish()
        pass(5000)
        assertEquals(emptyList<Boolean>(), results)
        assertTrue(show.open)
        show.close(owner, true)
        show.close(Any(), false)
        pass(1000)
        assertEquals(listOf(true), results)
    }

    @Test
    fun aProcessAsksForOneShowOnly() {
        val shows = OneShow()
        assertFalse(shows.spent)
        assertTrue(shows.begin(show))
        assertTrue(shows.spent)
        val other = AdShow(Any(), { _, _ -> }) {}
        assertFalse(shows.begin(other))
        assertTrue(shows.current === show)
        // Not even after the first is decided.
        show.created(screen)
        show.close(owner, false)
        finish()
        pass(1000)
        assertFalse(show.open)
        assertFalse(shows.begin(other))
        assertTrue(shows.spent)
    }

    @Test
    fun aCloseAfterTheDecisionChangesNothing() {
        show.created(screen)
        show.close(owner, true)
        finish()
        pass(1000)
        show.close(owner, false)
        finish()
        pass(5000)
        assertEquals(listOf(true), results)
    }

    @Test
    fun theGenuineCloseMayComeAfterTheScreenIsGone() {
        show.created(screen)
        finish()
        pass(60_000)
        assertTrue(show.open)
        show.close(owner, true)
        pass(1000)
        assertEquals(listOf(true), results)
        assertFalse(show.open)
    }

    @Test
    fun onlyTheScreenOfThisShowFinishedEndsIt() {
        show.created(screen)
        show.close(owner, true)
        show.ending(Any(), true)
        // Behind another app: it comes back.
        show.ending(screen, false)
        pass(60_000)
        assertTrue(show.open)
    }

    @Test
    fun aRecreatedScreenTakesOverTheWait() {
        show.created(Any())
        show.created(screen)
        show.close(owner, true)
        finish()
        pass(500)
        val next = Any()
        show.created(next)
        // A close while the new screen is in front waits for that screen.
        show.close(owner, true)
        pass(5000)
        assertEquals(emptyList<Boolean>(), results)
        show.ending(next, true)
        pass(1000)
        assertEquals(listOf(true), results)
    }
}
