package ir.gameone.game_app

/** Default adapter: no store SDK at all. */
class StoreBillingImpl : StoreBilling {
    override fun storeName() = "mock"

    override fun isSdkLinked() = false
}
