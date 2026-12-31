package ir.gameone.game_app

/**
 * The app id and rewarded placement of this build, from one string,
 * `PACKED_AD_IDS` of the flavor: `gameone.ads:APP:REWARDED`. It is one string so
 * that tool/check_apk_ads.py can read from the APK exactly which ids it has.
 * A store build without ids holds [NONE] twice, and never reaches the SDK.
 */
internal object AdIds {
    private const val NONE = "NO-AD-ID"
    private val parts = PACKED_AD_IDS.split(":")
    val APP = parts[1]
    val REWARDED = parts[2]
    val usable = APP != NONE && REWARDED != NONE
}
