package ir.gameone.game_app;

import android.app.Activity;
import com.adivery.sdk.AdiveryCallback;
import com.adivery.sdk.N;
import com.adivery.sdk.R0;
import java.io.File;
import kotlin.Unit;
import org.json.JSONException;
import org.json.JSONObject;

// The SDK's own video screen (R0, SDK 4.10.1) over an ad made up here, for
// AdVideoProbeActivity: its layout, its listeners and its progress check, with
// no network and nothing of the SDK configured. Java, as the classes are
// internal to Kotlin. It breaks, at compile time or in the probe, when the SDK
// changes. No doc comments here: on JDK 17 the Android lint of the release
// build crashes on those of a Java class that Kotlin uses.
final class SdkVideoScreen {
    // Never fetched: it only names the file the screen opens.
    private static final String ADDRESS = "https://probe.invalid/video";

    // Where the SDK expects the video to be.
    final File file;

    private final JSONObject config = new JSONObject();
    private final R0 screen;

    SdkVideoScreen(Activity activity, Runnable finished) throws JSONException {
        N.a.c(activity.getApplicationContext());
        file = new File(N.a.c(ADDRESS));
        config.put("call_to_action", "probe").put("advertiser", "probe")
                .put("headline", "probe").put("skip_offset", 0);
        com.adivery.sdk.networks.adivery.a ad = new com.adivery.sdk.networks.adivery.a(
                ADDRESS, new JSONObject().put("video", ADDRESS), config,
                new AdiveryCallback() {}, com.adivery.sdk.l.b);
        screen = new R0(activity, ad, () -> {
            finished.run();
            return Unit.INSTANCE;
        });
    }

    // What the SDK's activity does with it, in its own order.
    void create() {
        screen.d();
    }

    void resume() {
        screen.g();
    }

    void pause() {
        screen.f();
    }

    void destroy() {
        screen.e();
    }

    // REWARDED, ERROR or SKIPPED, as the SDK set it.
    String status() {
        return config.optString("video_status");
    }
}
