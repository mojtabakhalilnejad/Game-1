import pathlib
import re
import unittest

import check_apk_manifest as checker

ROOT = pathlib.Path(__file__).resolve().parent.parent

# aapt2 36.0.0 `dump xmltree --file AndroidManifest.xml` of an adtest release
# APK (arm64-v8a).
RECORDED = r"""N: android=http://schemas.android.com/apk/res/android (line=7)
  E: manifest (line=7)
    A: http://schemas.android.com/apk/res/android:versionCode(0x0101021b)=2900
    A: http://schemas.android.com/apk/res/android:versionName(0x0101021c)="0.1.0" (Raw: "0.1.0")
    A: http://schemas.android.com/apk/res/android:compileSdkVersion(0x01010572)=36
    A: http://schemas.android.com/apk/res/android:compileSdkVersionCodename(0x01010573)="16" (Raw: "16")
    A: package="ir.gameone.game_app.adtest" (Raw: "ir.gameone.game_app.adtest")
    A: platformBuildVersionCode=36
    A: platformBuildVersionName=16
      E: uses-sdk (line=12)
        A: http://schemas.android.com/apk/res/android:minSdkVersion(0x0101020c)=24
        A: http://schemas.android.com/apk/res/android:targetSdkVersion(0x01010270)=36
      E: queries (line=22)
          E: intent (line=23)
              E: action (line=24)
                A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.action.PROCESS_TEXT" (Raw: "android.intent.action.PROCESS_TEXT")
              E: data (line=26)
                A: http://schemas.android.com/apk/res/android:mimeType(0x01010026)="text/plain" (Raw: "text/plain")
          E: package (line=29)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="ir.mservices.market" (Raw: "ir.mservices.market")
          E: package (line=30)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="com.farsitel.bazaar" (Raw: "com.farsitel.bazaar")
          E: package (line=31)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="com.android.vending" (Raw: "com.android.vending")
          E: package (line=32)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="com.huawei.hwid" (Raw: "com.huawei.hwid")
          E: package (line=33)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="com.huawei.hms" (Raw: "com.huawei.hms")
          E: package (line=34)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="com.huawei.hwid.tv" (Raw: "com.huawei.hwid.tv")
          E: intent (line=36)
              E: action (line=37)
                A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.action.VIEW" (Raw: "android.intent.action.VIEW")
              E: data (line=39)
                A: http://schemas.android.com/apk/res/android:scheme(0x01010027)="myket" (Raw: "myket")
          E: intent (line=41)
              E: action (line=42)
                A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.action.VIEW" (Raw: "android.intent.action.VIEW")
              E: data (line=44)
                A: http://schemas.android.com/apk/res/android:scheme(0x01010027)="bazaar" (Raw: "bazaar")
          E: intent (line=46)
              E: action (line=47)
                A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.action.VIEW" (Raw: "android.intent.action.VIEW")
              E: data (line=49)
                A: http://schemas.android.com/apk/res/android:scheme(0x01010027)="market" (Raw: "market")
          E: intent (line=51)
              E: action (line=52)
                A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.action.VIEW" (Raw: "android.intent.action.VIEW")
              E: data (line=54)
                A: http://schemas.android.com/apk/res/android:scheme(0x01010027)="http" (Raw: "http")
          E: intent (line=56)
              E: action (line=57)
                A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.action.VIEW" (Raw: "android.intent.action.VIEW")
              E: data (line=59)
                A: http://schemas.android.com/apk/res/android:scheme(0x01010027)="https" (Raw: "https")
      E: uses-permission (line=63)
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.permission.INTERNET" (Raw: "android.permission.INTERNET")
      E: uses-permission (line=64)
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.permission.ACCESS_NETWORK_STATE" (Raw: "android.permission.ACCESS_NETWORK_STATE")
      E: permission (line=66)
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="ir.gameone.game_app.adtest.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION" (Raw: "ir.gameone.game_app.adtest.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION")
        A: http://schemas.android.com/apk/res/android:protectionLevel(0x01010009)=0x00000002
      E: uses-permission (line=70)
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="ir.gameone.game_app.adtest.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION" (Raw: "ir.gameone.game_app.adtest.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION")
      E: application (line=72)
        A: http://schemas.android.com/apk/res/android:label(0x01010001)=@0x7f0b0001
        A: http://schemas.android.com/apk/res/android:icon(0x01010002)=@0x7f0a0000
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="ir.gameone.game_app.GameApplication" (Raw: "ir.gameone.game_app.GameApplication")
        A: http://schemas.android.com/apk/res/android:extractNativeLibs(0x010104ea)=true
        A: http://schemas.android.com/apk/res/android:roundIcon(0x0101052c)=@0x7f0a0001
        A: http://schemas.android.com/apk/res/android:appComponentFactory(0x0101057a)="androidx.core.app.CoreComponentFactory" (Raw: "androidx.core.app.CoreComponentFactory")
          E: meta-data (line=81)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="com.adivery.sdk.TRACK_ADVERTISING_ID" (Raw: "com.adivery.sdk.TRACK_ADVERTISING_ID")
            A: http://schemas.android.com/apk/res/android:value(0x01010024)=false
          E: activity (line=85)
            A: http://schemas.android.com/apk/res/android:theme(0x01010000)=@0x7f0c0000
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="ir.gameone.game_app.MainActivity" (Raw: "ir.gameone.game_app.MainActivity")
            A: http://schemas.android.com/apk/res/android:exported(0x01010010)=true
            A: http://schemas.android.com/apk/res/android:taskAffinity(0x01010012)=""
            A: http://schemas.android.com/apk/res/android:launchMode(0x0101001d)=1
            A: http://schemas.android.com/apk/res/android:configChanges(0x0101001f)=0x40003fb4
            A: http://schemas.android.com/apk/res/android:windowSoftInputMode(0x0101022b)=0x00000010
            A: http://schemas.android.com/apk/res/android:hardwareAccelerated(0x010102d3)=true
              E: meta-data (line=101)
                A: http://schemas.android.com/apk/res/android:name(0x01010003)="io.flutter.embedding.android.NormalTheme" (Raw: "io.flutter.embedding.android.NormalTheme")
                A: http://schemas.android.com/apk/res/android:resource(0x01010025)=@0x7f0c0001
              E: intent-filter (line=105)
                  E: action (line=106)
                    A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.action.MAIN" (Raw: "android.intent.action.MAIN")
                  E: category (line=108)
                    A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.category.LAUNCHER" (Raw: "android.intent.category.LAUNCHER")
          E: meta-data (line=115)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="ir.gameone.game_app.BUILD_COMMIT" (Raw: "ir.gameone.game_app.BUILD_COMMIT")
            A: http://schemas.android.com/apk/res/android:value(0x01010024)="0123456789abcdef0123456789abcdef01234567" (Raw: "0123456789abcdef0123456789abcdef01234567")
          E: meta-data (line=122)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="ir.gameone.game_app.STORE_FLAVOR" (Raw: "ir.gameone.game_app.STORE_FLAVOR")
            A: http://schemas.android.com/apk/res/android:value(0x01010024)="adtest" (Raw: "adtest")
          E: meta-data (line=129)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="flutterEmbedding" (Raw: "flutterEmbedding")
            A: http://schemas.android.com/apk/res/android:value(0x01010024)=2
          E: meta-data (line=132)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="com.google.android.gms.ads.AD_MANAGER_APP" (Raw: "com.google.android.gms.ads.AD_MANAGER_APP")
            A: http://schemas.android.com/apk/res/android:value(0x01010024)=true
          E: activity (line=136)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="com.adivery.sdk.networks.adivery.AdActivity" (Raw: "com.adivery.sdk.networks.adivery.AdActivity")
            A: http://schemas.android.com/apk/res/android:exported(0x01010010)=false
            A: http://schemas.android.com/apk/res/android:screenOrientation(0x0101001e)=-1
          E: uses-library (line=141)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="androidx.window.extensions" (Raw: "androidx.window.extensions")
            A: http://schemas.android.com/apk/res/android:required(0x0101028e)=false
          E: uses-library (line=144)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="androidx.window.sidecar" (Raw: "androidx.window.sidecar")
            A: http://schemas.android.com/apk/res/android:required(0x0101028e)=false
          E: provider (line=148)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="androidx.startup.InitializationProvider" (Raw: "androidx.startup.InitializationProvider")
            A: http://schemas.android.com/apk/res/android:exported(0x01010010)=false
            A: http://schemas.android.com/apk/res/android:authorities(0x01010018)="ir.gameone.game_app.adtest.androidx-startup" (Raw: "ir.gameone.game_app.adtest.androidx-startup")
              E: meta-data (line=152)
                A: http://schemas.android.com/apk/res/android:name(0x01010003)="androidx.lifecycle.ProcessLifecycleInitializer" (Raw: "androidx.lifecycle.ProcessLifecycleInitializer")
                A: http://schemas.android.com/apk/res/android:value(0x01010024)="androidx.startup" (Raw: "androidx.startup")
              E: meta-data (line=155)
                A: http://schemas.android.com/apk/res/android:name(0x01010003)="androidx.profileinstaller.ProfileInstallerInitializer" (Raw: "androidx.profileinstaller.ProfileInstallerInitializer")
                A: http://schemas.android.com/apk/res/android:value(0x01010024)="androidx.startup" (Raw: "androidx.startup")
          E: receiver (line=160)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="androidx.profileinstaller.ProfileInstallReceiver" (Raw: "androidx.profileinstaller.ProfileInstallReceiver")
            A: http://schemas.android.com/apk/res/android:permission(0x01010006)="android.permission.DUMP" (Raw: "android.permission.DUMP")
            A: http://schemas.android.com/apk/res/android:enabled(0x0101000e)=true
            A: http://schemas.android.com/apk/res/android:exported(0x01010010)=true
            A: http://schemas.android.com/apk/res/android:directBootAware(0x01010505)=false
              E: intent-filter (line=166)
                  E: action (line=167)
                    A: http://schemas.android.com/apk/res/android:name(0x01010003)="androidx.profileinstaller.action.INSTALL_PROFILE" (Raw: "androidx.profileinstaller.action.INSTALL_PROFILE")
              E: intent-filter (line=169)
                  E: action (line=170)
                    A: http://schemas.android.com/apk/res/android:name(0x01010003)="androidx.profileinstaller.action.SKIP_FILE" (Raw: "androidx.profileinstaller.action.SKIP_FILE")
              E: intent-filter (line=172)
                  E: action (line=173)
                    A: http://schemas.android.com/apk/res/android:name(0x01010003)="androidx.profileinstaller.action.SAVE_PROFILE" (Raw: "androidx.profileinstaller.action.SAVE_PROFILE")
              E: intent-filter (line=175)
                  E: action (line=176)
                    A: http://schemas.android.com/apk/res/android:name(0x01010003)="androidx.profileinstaller.action.BENCHMARK_OPERATION" (Raw: "androidx.profileinstaller.action.BENCHMARK_OPERATION")
"""
SHA = "0123456789abcdef0123456789abcdef01234567"
URI = "http://schemas.android.com/apk/res/android:"
APP = re.search(r" *E: application \(line=\d+\)\n", RECORDED)[0]
QUERIES = re.search(r" *E: queries \(line=\d+\)\n", RECORDED)[0]


def string(name, number, value):
    return f'A: {URI}{name}(0x{number})="{value}" (Raw: "{value}")\n'


def named(element, name, *more, indent=10):
    """A child element with its android:name and more attribute lines."""
    pad = " " * indent
    lines = [string("name", "01010003", name), *more]
    return f"{pad}E: {element} (line=1)\n" + "".join(f"{pad}  {a}" for a in lines)


def exported(value):
    return f"A: {URI}exported(0x01010010)={value}\n"


def removed_block(text, start):
    """text without the element whose first line holds start, and its subtree."""
    lines = text.splitlines(True)
    first = next(i for i, x in enumerate(lines) if start in x)
    while not lines[first].lstrip().startswith("E:"):
        first -= 1
    depth = len(lines[first]) - len(lines[first].lstrip())
    end = first + 1
    while end < len(lines) and (
        lines[end].lstrip().startswith("A:")
        or len(lines[end]) - len(lines[end].lstrip()) > depth
    ):
        end += 1
    return "".join(lines[:first] + lines[end:])


class AdTestManifestTest(unittest.TestCase):
    def problems(self, text):
        return checker.problems_in("adtest", text, SHA)

    def assert_fails(self, text, expected):
        self.assertNotEqual(text, RECORDED, "the mutation changed nothing")
        problems = self.problems(text)
        self.assertTrue(any(expected in p for p in problems), problems)

    def add(self, extra, after=None):
        """extra after that line, or at the end: a child of <application>."""
        if after is None:
            return RECORDED + extra
        self.assertIn(after, RECORDED)
        return RECORDED.replace(after, after + extra, 1)

    def test_the_recorded_manifest_passes(self):
        self.assertEqual(self.problems(RECORDED), [])

    def store(self, flavor, text=RECORDED):
        """[text] as the manifest of that store: its id and marker, no probe."""
        text = text.replace("ir.gameone.game_app.adtest", checker.STORE_ID)
        return text.replace('"adtest" (Raw: "adtest")', f'"{flavor}" (Raw: "{flavor}")')

    def test_the_stores_have_the_same_exact_rules(self):
        extras = (
            (named("uses-permission", "com.google.android.gms.permission.AD_ID",
                   indent=6), "requests permission"),
            (named("receiver", "a.B", exported("true")), "exported <receiver> a.B"),
            (named("activity", checker.REMOVED[1], exported("false")),
             "must be removed"),
        )
        for flavor in ("bazaar", "myket"):
            good = self.store(flavor)
            self.assertEqual(checker.problems_in(flavor, good, SHA), [])
            extra_query = named("package", "com.example.other")
            bad = [(self.add(extra, None), said) for extra, said in extras]
            bad.append((self.add(extra_query, QUERIES), "not listed"))
            bad.append((removed_block(RECORDED, f'="{checker.TRACK}"'), "not false"))
            for name in checker.NETWORK:
                bad.append((removed_block(RECORDED, f'="{name}"'), "does not request"))
            for text, said in bad:
                problems = checker.problems_in(flavor, self.store(flavor, text), SHA)
                self.assertTrue(any(said in p for p in problems), (said, problems))

    def test_it_is_no_other_flavor(self):
        self.assertIn(
            "android.permission.INTERNET",
            " / ".join(checker.problems_in("mock", RECORDED)),
        )
        for flavor in ("mock", "bazaar", "myket"):
            problems = " / ".join(checker.problems_in(flavor, RECORDED))
            for expected in ("package", "built as"):
                self.assertIn(expected, problems)

    def test_both_network_permissions_are_needed_and_no_other(self):
        for name in checker.NETWORK:
            self.assert_fails(removed_block(RECORDED, f'="{name}"'),
                              f"does not request {name}")
        for name in (
            "com.google.android.gms.permission.AD_ID",
            "android.permission.ACCESS_COARSE_LOCATION",
            "android.permission.READ_PHONE_STATE",
            "android.permission.QUERY_ALL_PACKAGES",
            "com.android.vending.BILLING",
        ):
            text = RECORDED.replace(
                "android.permission.ACCESS_NETWORK_STATE", name
            )
            self.assert_fails(text, f"requests permission {name}")
            extra = named("uses-permission", name, indent=6)
            self.assert_fails(self.add(extra), name)
        sdk23 = named("uses-permission-sdk-23", "android.permission.INTERNET")
        self.assert_fails(self.add(sdk23), "requests permission")

    def test_nothing_else_may_be_exported(self):
        for element in checker.COMPONENTS:
            extra = named(element, "a.B", exported("true"))
            self.assert_fails(self.add(extra), f"exported <{element}> a.B")
            # Without the attribute, an intent filter exports it.
            extra = named(element, "a.B") + "            E: intent-filter (line=1)\n"
            self.assert_fails(self.add(extra), f"exported <{element}> a.B")
            self.assertEqual(
                self.problems(self.add(named(element, "a.B", exported("false")))), []
            )
        private = named("activity", "com.adivery.X", exported("false"))
        self.assertEqual(self.problems(self.add(private)), [])

    def test_the_profile_receiver_only_behind_dump(self):
        self.assert_fails(
            RECORDED.replace("android.permission.DUMP", "a.b.WEAK"),
            f"exported <receiver> {checker.PROFILE_RECEIVER}",
        )
        line = next(x for x in RECORDED.splitlines(True)
                    if "android.permission.DUMP" in x)
        self.assert_fails(RECORDED.replace(line, ""), "exported <receiver>")

    def test_the_removed_parts_fail_even_if_not_exported(self):
        for name, element in zip(checker.REMOVED, ("receiver", "activity", "meta-data")):
            extra = named(element, name, exported("false"))
            self.assert_fails(self.add(extra), f"{name} must be removed")

    def test_the_advertising_id_stays_off(self):
        line = f"A: {URI}value(0x01010024)=false"
        self.assertIn(line, RECORDED)
        self.assert_fails(RECORDED.replace(line, line.replace("false", "true"), 1),
                          "not false once")
        without = removed_block(RECORDED, f'="{checker.TRACK}"')
        self.assert_fails(without, "is [], not false")
        twice = named("meta-data", checker.TRACK, line + "\n")
        self.assert_fails(self.add(twice), "not false once")

    def test_no_cleartext_traffic(self):
        for attribute, expected in (
            (f"A: {URI}usesCleartextTraffic(0x010104ec)=true", "cleartext"),
            (f"A: {URI}networkSecurityConfig(0x01010527)=@0x7f010000", "security"),
        ):
            self.assert_fails(self.add(f"        {attribute}\n", APP), expected)

    def test_queries_hold_only_what_is_listed(self):
        for name in ("com.example.other", "com.farsitel.bazaar.more"):
            extra = named("package", name)
            self.assert_fails(self.add(extra, QUERIES), "not listed")
        self.assert_fails(
            RECORDED.replace('"myket" (Raw: "myket")', '"tel" (Raw: "tel")'),
            "not listed",
        )
        self.assert_fails(
            RECORDED.replace("android.intent.action.VIEW", "a.b.OTHER", 1),
            "not listed",
        )
        provider = named("provider", "a.b")
        self.assert_fails(self.add(provider, QUERIES), "not listed")

    def test_a_store_is_named_in_queries_only(self):
        for name in ("ir.mservices.market", "com.farsitel.bazaar"):
            self.assert_fails(
                self.add(named("meta-data", name)), "names a store or billing"
            )

    def test_the_gradle_and_native_side(self):
        app = ROOT / "app/android/app"
        gradle = (app / "build.gradle.kts").read_text(encoding="utf-8")
        block = re.search(r'create\("adtest"\) \{(.*?)\n        \}', gradle, re.S)[1]
        self.assertIn('applicationIdSuffix = ".adtest"', block)
        sdk = re.findall(r'"com\.adivery:sdk:([^"]+)"', gradle)
        # One declaration, for the three flavors, and the pin of the same file.
        self.assertEqual(sdk, ["4.10.1", "4.10.1"])
        self.assertIn('adFlavors.forEach { "${it}Implementation"(', gradle)
        self.assertIn('val adFlavors = listOf("bazaar", "myket", "adtest")', gradle)
        self.assertIn("src/ads/AndroidManifest.xml", gradle)
        self.assertIn(
            "61b4ac1cc21b6c6d04ec8c1d1a5f253e06654b5176d5f8eee6743e9233aad57f", gradle
        )
        source = "\n".join(
            p.read_text(encoding="utf-8") for p in (app / "src").rglob("*.kt")
        )
        self.assertNotIn("setUserId", source)
        for folder in ("main", "mock", "stores"):
            for path in (app / "src" / folder).rglob("*.kt"):
                self.assertNotIn("adivery", path.read_text(encoding="utf-8").lower())
        # Only adtest has the probe and its video.
        for folder in ("main", "mock", "ads", "stores"):
            for path in (app / "src" / folder).rglob("*"):
                self.assertNotIn("Probe", path.name)
                self.assertNotEqual(path.suffix, ".mp4")


if __name__ == "__main__":
    unittest.main()
