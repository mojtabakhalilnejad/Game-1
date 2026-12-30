package ir.gameone.game_app

/**
 * The only seam between the app and a store's billing SDK. Each flavor source
 * set holds one `StoreBillingImpl`. No flavor has a store SDK, a purchase call
 * or a store key.
 */
interface StoreBilling {
    fun storeName(): String

    /** True when a real class of the store's SDK is present in this APK. */
    fun isSdkLinked(): Boolean
}
