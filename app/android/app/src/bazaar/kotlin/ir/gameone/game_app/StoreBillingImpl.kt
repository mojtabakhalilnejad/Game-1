package ir.gameone.game_app

import ir.cafebazaar.poolakey.Payment

class StoreBillingImpl : StoreBilling {
    override fun storeName() = "bazaar"

    // The class reference makes the build fail if Poolakey is missing.
    override fun isSdkLinked() =
        Payment::class.java.name.startsWith("ir.cafebazaar.poolakey.")
}
