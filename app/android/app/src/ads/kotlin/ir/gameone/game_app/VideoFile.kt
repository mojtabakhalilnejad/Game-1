package ir.gameone.game_app

import java.io.File
import java.io.RandomAccessFile

// Plain Kotlin, tested on the JVM (src/testAdtest).

/**
 * Whether [file] is a whole MP4: true if its boxes fill it exactly and hold
 * `moov` and `mdat`; false if it is an MP4 and is not; null if that cannot be
 * told (another format, or a box that runs to the end of the file).
 */
fun wholeMp4(file: File): Boolean? {
    val length = file.length()
    if (length < 8) return false
    RandomAccessFile(file, "r").use { input ->
        var at = 0L
        val found = mutableSetOf<String>()
        while (at < length) {
            if (length - at < 8) return false
            input.seek(at)
            var size = input.readInt().toLong() and 0xffffffffL
            val type = ByteArray(4).also { input.readFully(it) }.toString(Charsets.ISO_8859_1)
            if (at == 0L && type != "ftyp") return null
            if (size == 0L) return null
            if (size == 1L) {
                if (length - at < 16) return false
                size = input.readLong()
                if (size < 16) return false
            } else if (size < 8) {
                return false
            }
            if (size > length - at) return false
            found.add(type)
            at += size
        }
        return "moov" in found && "mdat" in found
    }
}

/**
 * Waits for a video file that another part of the app is still writing, under
 * its final name and with no size known beforehand, as the SDK does.
 *
 * A whole MP4 is ready at once. A file of which that cannot be told is ready
 * when its size has not changed for [STABLE_MILLISECONDS], longer than the
 * 10 s after which the SDK's download gives up a silent connection and deletes
 * the file. Either way [readable] must accept it. After [LIMIT_MILLISECONDS]
 * the wait is given up: the SDK's own time-outs for connecting and for reading
 * are 10 s each, and a player should not look at a black screen for longer.
 */
class FileWait(
    private val file: File,
    private val startedAt: Long,
    private val readable: (File) -> Boolean,
) {
    enum class State { WAIT, READY, GIVE_UP }

    private var size = -1L
    private var since = startedAt

    fun check(now: Long): State {
        val length = if (file.isFile) file.length() else -1L
        if (length != size) {
            size = length
            since = now
        }
        if (complete(now) && readable(file)) return State.READY
        return if (now - startedAt >= LIMIT_MILLISECONDS) State.GIVE_UP else State.WAIT
    }

    private fun complete(now: Long): Boolean = try {
        wholeMp4(file) ?: (now - since >= STABLE_MILLISECONDS)
    } catch (error: java.io.IOException) {
        // Gone or cut while it was read.
        false
    }

    companion object {
        const val STABLE_MILLISECONDS = 12_000L
        const val LIMIT_MILLISECONDS = 25_000L
    }
}

/** For the log. */
fun describe(file: File): String =
    if (file.isFile) "bytes=${file.length()}" else "missing"
