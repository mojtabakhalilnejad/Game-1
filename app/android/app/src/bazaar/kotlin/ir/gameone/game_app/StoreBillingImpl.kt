package ir.gameone.game_app

/** Cafe Bazaar. No billing SDK: this version sells nothing. */
class StoreBillingImpl : StoreBilling {
    override fun storeName() = "bazaar"

    override fun isSdkLinked() = false
}
