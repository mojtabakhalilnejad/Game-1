package ir.gameone.game_app

import android.app.Application
import android.os.SystemClock

class GameApplication : Application() {
    override fun onCreate() {
        createdAt = SystemClock.elapsedRealtime()
        super.onCreate()
    }

    companion object {
        var createdAt = 0L
            private set
    }
}
