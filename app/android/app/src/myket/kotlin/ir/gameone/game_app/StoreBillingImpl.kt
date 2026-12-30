package ir.gameone.game_app

/** Myket. No billing SDK: this version sells nothing. */
class StoreBillingImpl : StoreBilling {
    override fun storeName() = "myket"

    override fun isSdkLinked() = false
}
