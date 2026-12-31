package ir.gameone.game_app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.io.File

class VideoFileTest {
    @get:Rule
    val folder = TemporaryFolder()

    private fun box(type: String, content: Int, size: Int = content + 8): ByteArray {
        val bytes = ByteArrayOutputStream()
        DataOutputStream(bytes).apply {
            writeInt(size)
            writeBytes(type)
            write(ByteArray(content))
        }
        return bytes.toByteArray()
    }

    private fun largeBox(type: String, content: Int): ByteArray {
        val bytes = ByteArrayOutputStream()
        DataOutputStream(bytes).apply {
            writeInt(1)
            writeBytes(type)
            writeLong(content + 16L)
            write(ByteArray(content))
        }
        return bytes.toByteArray()
    }

    private val head = box("ftyp", 8) + box("moov", 40)
    private val whole = head + box("mdat", 100)

    private fun file(bytes: ByteArray): File =
        folder.newFile().apply { writeBytes(bytes) }

    @Test
    fun aWholeMp4() {
        assertEquals(true, wholeMp4(file(whole)))
        assertEquals(true, wholeMp4(file(head + largeBox("mdat", 100))))
    }

    @Test
    fun everyCutOfItIsNot() {
        for (length in 0 until whole.size) {
            assertEquals("cut at $length", false, wholeMp4(file(whole.copyOf(length))))
        }
    }

    @Test
    fun bothMoovAndMdatAreNeeded() {
        assertEquals(false, wholeMp4(file(box("ftyp", 8) + box("mdat", 100))))
        assertEquals(false, wholeMp4(file(head)))
    }

    @Test
    fun brokenSizes() {
        assertEquals(false, wholeMp4(file(head + box("mdat", 100, size = 4))))
        assertEquals(false, wholeMp4(file(whole + ByteArray(3))))
        // Moov and mdat are there, and a later box is cut.
        assertEquals(false, wholeMp4(file(whole + box("free", 4, size = 40))))
    }

    @Test
    fun whatCannotBeTold() {
        assertNull(wholeMp4(file("not a video at all".toByteArray())))
        assertNull(wholeMp4(file(head + box("mdat", 100, size = 0))))
    }

    private fun states(wait: FileWait, vararg times: Long) = times.map { wait.check(it) }

    @Test
    fun aFileThatArrivesInParts() {
        val file = File(folder.root, "late")
        val wait = FileWait(file, 1000) { true }
        assertEquals(FileWait.State.WAIT, wait.check(1000))
        file.writeBytes(head)
        assertEquals(FileWait.State.WAIT, wait.check(2000))
        // Unchanged for long: still not a whole MP4.
        assertEquals(FileWait.State.WAIT, wait.check(20_000))
        file.writeBytes(whole)
        assertEquals(FileWait.State.READY, wait.check(20_250))
    }

    @Test
    fun aFileThatNeverArrives() {
        val wait = FileWait(File(folder.root, "never"), 1000) { true }
        assertEquals(
            listOf(FileWait.State.WAIT, FileWait.State.WAIT, FileWait.State.GIVE_UP),
            states(wait, 1000, 25_999, 26_000),
        )
    }

    @Test
    fun anUnreadableFileIsGivenUp() {
        val wait = FileWait(file(whole), 0) { false }
        assertEquals(
            listOf(FileWait.State.WAIT, FileWait.State.GIVE_UP),
            states(wait, 100, 25_000),
        )
    }

    @Test
    fun anotherFormatMustStopGrowing() {
        val file = file(ByteArray(100) { 7 })
        val wait = FileWait(file, 0) { true }
        assertEquals(FileWait.State.WAIT, wait.check(0))
        assertEquals(FileWait.State.WAIT, wait.check(11_999))
        file.appendBytes(ByteArray(1))
        assertEquals(FileWait.State.WAIT, wait.check(12_000))
        assertEquals(FileWait.State.WAIT, wait.check(23_999))
        assertEquals(FileWait.State.READY, wait.check(24_000))
    }

    @Test
    fun anEmptyFileIsNeverReady() {
        val wait = FileWait(file(ByteArray(0)), 0) { true }
        assertEquals(
            listOf(FileWait.State.WAIT, FileWait.State.WAIT, FileWait.State.GIVE_UP),
            states(wait, 0, 20_000, 25_000),
        )
    }
}
