package ir.gameone.game_app

/** The test build of the ad SDK: not a store, no billing SDK. */
class StoreBillingImpl : StoreBilling {
    override fun storeName() = "adtest"

    override fun isSdkLinked() = false
}
