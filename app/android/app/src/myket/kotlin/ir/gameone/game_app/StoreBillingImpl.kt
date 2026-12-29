package ir.gameone.game_app

import ir.myket.billingclient.IabHelper

class StoreBillingImpl : StoreBilling {
    override fun storeName() = "myket"

    // The class reference makes the build fail if the Myket SDK is missing.
    override fun isSdkLinked() =
        IabHelper::class.java.name.startsWith("ir.myket.billingclient.")
}
