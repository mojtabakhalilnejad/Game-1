import contextlib
import io
import os
import pathlib
import re
import unittest
from unittest import mock

import check_apk_manifest as checker

ROOT = pathlib.Path(__file__).resolve().parent.parent

# aapt2 36.0.0 `dump xmltree --file AndroidManifest.xml` of a bazaar release
# APK (arm64-v8a), cut after MainActivity's launcher filter. The two network
# permissions and TRACK_ADVERTISING_ID came with the ad SDK.
RECORDED = r"""N: android=http://schemas.android.com/apk/res/android (line=2)
  E: manifest (line=2)
    A: http://schemas.android.com/apk/res/android:versionCode(0x0101021b)=2001
    A: http://schemas.android.com/apk/res/android:versionName(0x0101021c)="0.1.0" (Raw: "0.1.0")
    A: http://schemas.android.com/apk/res/android:compileSdkVersion(0x01010572)=36
    A: http://schemas.android.com/apk/res/android:compileSdkVersionCodename(0x01010573)="16" (Raw: "16")
    A: package="ir.baazistudio.lastvisit" (Raw: "ir.baazistudio.lastvisit")
    A: platformBuildVersionCode=36
    A: platformBuildVersionName=16
      E: uses-sdk (line=7)
        A: http://schemas.android.com/apk/res/android:minSdkVersion(0x0101020c)=24
        A: http://schemas.android.com/apk/res/android:targetSdkVersion(0x01010270)=36
      E: queries (line=17)
          E: intent (line=18)
              E: action (line=19)
                A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.action.PROCESS_TEXT" (Raw: "android.intent.action.PROCESS_TEXT")
              E: data (line=21)
                A: http://schemas.android.com/apk/res/android:mimeType(0x01010026)="text/plain" (Raw: "text/plain")
      E: uses-permission (line=23)
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.permission.INTERNET" (Raw: "android.permission.INTERNET")
      E: uses-permission (line=24)
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.permission.ACCESS_NETWORK_STATE" (Raw: "android.permission.ACCESS_NETWORK_STATE")
      E: permission (line=25)
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="ir.baazistudio.lastvisit.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION" (Raw: "ir.baazistudio.lastvisit.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION")
        A: http://schemas.android.com/apk/res/android:protectionLevel(0x01010009)=0x00000002
      E: uses-permission (line=29)
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="ir.baazistudio.lastvisit.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION" (Raw: "ir.baazistudio.lastvisit.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION")
      E: application (line=31)
        A: http://schemas.android.com/apk/res/android:label(0x01010001)="Game One" (Raw: "Game One")
        A: http://schemas.android.com/apk/res/android:icon(0x01010002)=@0x7f0a0000
        A: http://schemas.android.com/apk/res/android:name(0x01010003)="ir.gameone.game_app.GameApplication" (Raw: "ir.gameone.game_app.GameApplication")
        A: http://schemas.android.com/apk/res/android:extractNativeLibs(0x010104ea)=true
        A: http://schemas.android.com/apk/res/android:appComponentFactory(0x0101057a)="androidx.core.app.CoreComponentFactory" (Raw: "androidx.core.app.CoreComponentFactory")
          E: activity (line=37)
            A: http://schemas.android.com/apk/res/android:theme(0x01010000)=@0x7f0c0000
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="ir.gameone.game_app.MainActivity" (Raw: "ir.gameone.game_app.MainActivity")
            A: http://schemas.android.com/apk/res/android:exported(0x01010010)=true
            A: http://schemas.android.com/apk/res/android:taskAffinity(0x01010012)=""
            A: http://schemas.android.com/apk/res/android:launchMode(0x0101001d)=1
            A: http://schemas.android.com/apk/res/android:configChanges(0x0101001f)=0x40003fb4
            A: http://schemas.android.com/apk/res/android:windowSoftInputMode(0x0101022b)=0x00000010
            A: http://schemas.android.com/apk/res/android:hardwareAccelerated(0x010102d3)=true
              E: meta-data (line=53)
                A: http://schemas.android.com/apk/res/android:name(0x01010003)="io.flutter.embedding.android.NormalTheme" (Raw: "io.flutter.embedding.android.NormalTheme")
                A: http://schemas.android.com/apk/res/android:resource(0x01010025)=@0x7f0c0001
              E: intent-filter (line=57)
                  E: action (line=58)
                    A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.action.MAIN" (Raw: "android.intent.action.MAIN")
                  E: category (line=60)
                    A: http://schemas.android.com/apk/res/android:name(0x01010003)="android.intent.category.LAUNCHER" (Raw: "android.intent.category.LAUNCHER")
          E: meta-data (line=63)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="com.adivery.sdk.TRACK_ADVERTISING_ID" (Raw: "com.adivery.sdk.TRACK_ADVERTISING_ID")
            A: http://schemas.android.com/apk/res/android:value(0x01010024)=false
          E: meta-data (line=65)
            A: http://schemas.android.com/apk/res/android:name(0x01010003)="ir.gameone.game_app.BUILD_COMMIT" (Raw: "ir.gameone.game_app.BUILD_COMMIT")
            A: http://schemas.android.com/apk/res/android:value(0x01010024)="0123456789abcdef0123456789abcdef01234567" (Raw: "0123456789abcdef0123456789abcdef01234567")
"""
SHA = "0123456789abcdef0123456789abcdef01234567"


def marker(flavor):
    """The flavor's <meta-data>, as aapt2 prints it."""
    name = "ir.gameone.game_app.STORE_FLAVOR"
    uri = "http://schemas.android.com/apk/res/android:"
    return (
        "          E: meta-data (line=68)\n"
        f'            A: {uri}name(0x01010003)="{name}" (Raw: "{name}")\n'
        f'            A: {uri}value(0x01010024)="{flavor}" (Raw: "{flavor}")\n'
    )


# As recorded, before the marker existed: the manifest of an older APK.
UNMARKED = RECORDED
RECORDED = UNMARKED + marker("bazaar")


def without_sdk(text):
    """[text] without what the ad SDK adds: what a mock manifest holds."""
    text = re.sub(r" *E: uses-permission \(line=2[34]\)\n.*\n", "", text)
    return re.sub(r" *E: meta-data \(line=63\)\n.*\n.*\n", "", text)


def as_mock(package=None):
    """RECORDED as the manifest of a mock APK, by default with the mock id."""
    package = package or checker.PACKAGES["mock"]
    return (
        without_sdk(marked("mock"))
        .replace(checker.STORE_ID + ".DYNAMIC", package + ".DYNAMIC")
        .replace(f'"{checker.STORE_ID}"', f'"{package}"')
    )


def marked(flavor, text=None):
    return (RECORDED if text is None else text).replace(marker("bazaar"), marker(flavor))


APP = "      E: application (line=31)\n"
URI = "http://schemas.android.com/apk/res/android:"


def permission_request(name, element="uses-permission"):
    return (
        f"      E: {element} (line=30)\n"
        f'        A: {URI}name(0x01010003)="{name}" (Raw: "{name}")\n'
    )


def with_lines(extra, before=APP):
    assert before in RECORDED
    return RECORDED.replace(before, extra + before, 1)


class CheckApkManifestTest(unittest.TestCase):
    def assert_fails(self, text, expected, flavor="bazaar"):
        problems = checker.problems_in(flavor, text)
        self.assertTrue(any(expected in p for p in problems), problems)

    def test_each_store_passes_with_its_own_marker(self):
        self.assertEqual(checker.problems_in("bazaar", RECORDED), [])
        self.assertEqual(checker.problems_in("myket", marked("myket")), [])

    def test_the_marker_must_be_there_once_and_name_the_flavor(self):
        for flavor, other in (("bazaar", "myket"), ("myket", "bazaar")):
            self.assert_fails(marked(other), f"built as flavor '{other}'", flavor)
        for value in ("mock", "", "Bazaar", "bazaar "):
            self.assert_fails(marked(value), "built as flavor")
        self.assert_fails(UNMARKED, "0 <meta-data> entries")
        for second in ("bazaar", "myket"):
            self.assert_fails(RECORDED + marker(second), "2 <meta-data> entries")
        # A marker without a value.
        line = marker("bazaar").splitlines(True)[2]
        self.assert_fails(RECORDED.replace(line, ""), "built as flavor ''")

    def test_only_the_markers_own_value_may_name_a_store(self):
        other = marker("bazaar").replace("STORE_FLAVOR", "OTHER")
        self.assert_fails(RECORDED + other, "names a store")
        line = f'            A: {URI}label(0x01010001)="bazaar" (Raw: "bazaar")\n'
        self.assert_fails(RECORDED + line, "names a store")

    def test_the_build_commit_must_be_there_once_and_match(self):
        self.assertEqual(checker.problems_in("bazaar", RECORDED, SHA), [])
        problems = checker.problems_in("bazaar", RECORDED, "f" * 40)
        self.assertEqual(problems, [f"built from commit {SHA}, not {'f' * 40}"])
        for value in ("unknown", SHA[:7], SHA.upper(), ""):
            self.assert_fails(RECORDED.replace(SHA, value), "not 40 lowercase hex")
        entry = RECORDED[RECORDED.index("          E: meta-data (line=65)") :]
        self.assert_fails(RECORDED.replace(entry, ""), "0 <meta-data> entries")
        self.assert_fails(RECORDED + entry, "2 <meta-data> entries")

    def test_the_commit_option_of_main(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for argv in (["--commit"], ["--commit", SHA], ["--commit", "", "a.apk"]):
                self.assertEqual(checker.main(["bazaar", *argv]), 2)
        with (
            mock.patch.object(checker.sign_mock, "build_tool", return_value="aapt2"),
            mock.patch.object(checker.sign_mock, "run", return_value=RECORDED),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            for commit, code in ((SHA, 0), ("f" * 40, 1)):
                argv = ["bazaar", "--commit", commit, "a.apk"]
                self.assertEqual(checker.main(argv), code)

    def test_gradle_and_the_manifest_fill_the_commit(self):
        app = ROOT / "app/android/app"
        manifest = (app / "src/main/AndroidManifest.xml").read_text()
        self.assertIn(f'android:name="{checker.COMMIT_KEY}"', manifest)
        self.assertIn('android:value="${buildCommit}"', manifest)
        gradle = (app / "build.gradle.kts").read_text()
        self.assertIn('manifestPlaceholders["buildCommit"]', gradle)
        self.assertIn(f'android:name="{checker.FLAVOR_KEY}"', manifest)
        self.assertIn('android:value="${storeFlavor}"', manifest)
        # Every flavor sets it, from its own name.
        for flavor in checker.PACKAGES:
            block = re.search(rf'create\("{flavor}"\) \{{(.*?)\n        \}}', gradle, re.S)
            self.assertIn('manifestPlaceholders["storeFlavor"] = name', block[1])

    def test_the_mock_id_has_its_suffix(self):
        self.assertEqual(checker.problems_in("mock", as_mock()), [])

    def test_the_private_test_id_passes_only_with_its_option(self):
        private = as_mock(checker.PRIVATE_TEST)
        self.assertEqual(
            checker.problems_in("mock", private, SHA, private_test=True), []
        )
        for flavor in checker.PACKAGES:
            self.assert_fails(private, "package", flavor=flavor)
        # The option accepts that id alone: not the public mock app.
        public = as_mock(checker.PACKAGES["mock"])
        self.assertTrue(checker.problems_in("mock", public, private_test=True))

    def test_the_private_test_option_of_main(self):
        private = as_mock(checker.PRIVATE_TEST)
        with contextlib.redirect_stderr(io.StringIO()):
            for argv in (["bazaar", "--private-test", "a.apk"],
                         ["myket", "--private-test", "a.apk"],
                         ["mock", "--private-test"]):
                self.assertEqual(checker.main(argv), 2, argv)
        with (
            mock.patch.object(checker.sign_mock, "build_tool", return_value="aapt2"),
            mock.patch.object(checker.sign_mock, "run", return_value=private),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            for options, code in (
                (["--private-test", "--commit", SHA], 0),
                (["--commit", SHA], 1),
            ):
                self.assertEqual(checker.main(["mock", *options, "a.apk"]), code)

    def test_the_public_ci_never_accepts_the_private_test_id(self):
        for workflow in (ROOT / ".github/workflows").glob("*.yml"):
            text = workflow.read_text(encoding="utf-8")
            self.assertNotIn("--private-test", text, workflow.name)
            self.assertNotIn("privateTest", text, workflow.name)

    def test_wrong_id_fails(self):
        self.assert_fails(RECORDED, "package", flavor="mock")
        self.assert_fails(
            RECORDED.replace('package="ir.baazistudio.lastvisit"', 'package="a.b"'),
            "package a.b",
        )

    def test_internet_fails_however_it_is_requested(self):
        mock_text = as_mock()
        for element in ("uses-permission", "uses-permission-sdk-23"):
            request = permission_request("android.permission.INTERNET", element)
            self.assert_fails(
                mock_text.replace(APP, request + APP),
                "requests permission android.permission.INTERNET", "mock",
            )
        # A store flavor has the two network permissions, asked the usual way.
        self.assert_fails(
            with_lines(permission_request(
                "android.permission.INTERNET", "uses-permission-sdk-23")),
            "requests permission android.permission.INTERNET",
        )

    def test_billing_and_other_permissions_fail(self):
        for name in (
            "com.farsitel.bazaar.permission.PAY_THROUGH_BAZAAR",
            "ir.mservices.market.BILLING",
            "com.android.vending.BILLING",
            "com.google.android.gms.permission.AD_ID",
        ):
            self.assert_fails(with_lines(permission_request(name)), name)
        network = "android.permission.ACCESS_NETWORK_STATE"
        self.assert_fails(
            as_mock().replace(APP, permission_request(network) + APP), network, "mock"
        )

    def test_a_request_without_a_name_fails(self):
        self.assert_fails(
            with_lines("      E: uses-permission (line=30)\n"), "permission None"
        )

    def test_another_declared_or_weaker_permission_fails(self):
        self.assert_fails(
            with_lines(permission_request("a.b.C", "permission")), "declares"
        )
        self.assert_fails(
            RECORDED.replace("=0x00000002\n", "=0x00000000\n"), "declares"
        )

    def test_debuggable_and_test_only_fail(self):
        for flag, number in (("debuggable", "0101000f"), ("testOnly", "01010272")):
            for value in ("true", "(type 0x12)0xffffffff"):
                line = f"        A: {URI}{flag}(0x{number})={value}\n"
                text = RECORDED.replace(APP, APP + line)
                self.assert_fails(text, f"sets {flag}")
            # The resource id counts, whatever the name says.
            line = f"        A: {URI}x(0x{number})=true\n"
            self.assert_fails(RECORDED.replace(APP, APP + line), f"sets {flag}")
            line = f"        A: {URI}{flag}(0x{number})=false\n"
            self.assertEqual(
                checker.problems_in("bazaar", RECORDED.replace(APP, APP + line)), []
            )

    def test_an_attribute_that_would_replace_another_fails(self):
        internet = "android.permission.INTERNET"
        request = permission_request(internet)
        own = f"{checker.ID}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"
        for second in (
            f'{URI}name(0x01010003)="{own}" (Raw: "{own}")',
            f'{URI}other(0x01010003)="{own}" (Raw: "{own}")',
            f'name(0x01010003)="{own}" (Raw: "{own}")',
        ):
            text = with_lines(f"{request}        A: {second}\n")
            self.assert_fails(text, "cannot read")
        package = '    A: package="ir.baazistudio.lastvisit" (Raw: "ir.baazistudio.lastvisit")\n'
        self.assert_fails(RECORDED.replace(package, package * 2), "cannot read")

    def test_an_android_name_without_its_resource_id_fails(self):
        for attribute in (f"{URI}debuggable=false", f"{URI}name(0x01010099)=1"):
            text = RECORDED.replace(APP, f"{APP}        A: {attribute}\n")
            self.assert_fails(text, "cannot read")

    def test_an_attribute_that_is_not_androids_is_not_taken_as_it(self):
        own = f"{checker.ID}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"
        for space in ("", "http://example.invalid/x:", "android:"):
            plain = f'        A: {space}name="{own}" (Raw: "{own}")\n'
            # It cannot hide the android one ...
            request = permission_request("android.permission.CAMERA")
            for text in (request + plain, request.replace("\n", f"\n{plain}", 1)):
                self.assert_fails(
                    with_lines(text),
                    "requests permission android.permission.CAMERA",
                )
            # ... nor stand in for it.
            self.assert_fails(
                with_lines(f"      E: uses-permission (line=30)\n{plain}"),
                "requests permission None",
            )
            # Android does not read it as the flag, beside the real one or alone.
            line = f"        A: {space}debuggable=false\n"
            real = f"        A: {URI}debuggable(0x0101000f)=true\n"
            for lines in (real + line, line + real):
                self.assert_fails(
                    RECORDED.replace(APP, APP + lines), "sets debuggable"
                )
            text = RECORDED.replace(APP, f"{APP}        A: {space}debuggable=true\n")
            self.assertEqual(checker.problems_in("bazaar", text), [])

    def test_a_store_package_in_queries_fails(self):
        for name in ("com.farsitel.bazaar", "ir.mservices.market"):
            query = permission_request(name, "package")
            text = with_lines(query, "          E: intent (line=18)\n")
            self.assert_fails(text, name)

    def test_output_that_cannot_be_read_fails(self):
        for text in (
            "",
            "\n",
            "error: failed to open APK\n",
            RECORDED + "W: something new\n",
            RECORDED.replace(APP, ""),
            RECORDED.replace("E: manifest", "E: other"),
            RECORDED.split("\n")[0] + "\n",
        ):
            self.assert_fails(text, "cannot read")

    def test_main_reports_a_failing_tool_and_a_bad_call(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(checker.main([]), 2)
            self.assertEqual(checker.main(["play", "a.apk"]), 2)
        with (
            mock.patch.dict(os.environ, {"ANDROID_HOME": ""}),
            contextlib.redirect_stdout(io.StringIO()) as said,
        ):
            self.assertEqual(checker.main(["bazaar", "a.apk"]), 1)
        self.assertIn("aapt2", said.getvalue())

    def test_main_passes_and_fails_on_what_aapt2_says(self):
        for text, code in ((RECORDED, 0), ("", 1)):
            with (
                mock.patch.object(checker.sign_mock, "build_tool", return_value="aapt2"),
                mock.patch.object(checker.sign_mock, "run", return_value=text),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(checker.main(["bazaar", "a.apk"]), code)

    def test_the_ids_are_those_of_the_gradle_file(self):
        gradle = (ROOT / "app/android/app/build.gradle.kts").read_text()
        self.assertIn(f'applicationId = "{checker.ID}"', gradle)
        self.assertIn('applicationIdSuffix = ".mock"', gradle)
        suffix = checker.PRIVATE_TEST.removeprefix(checker.ID)
        self.assertIn(
            f'if (privateTest) applicationIdSuffix = "{suffix}"', gradle
        )
        self.assertIn('applicationIdSuffix = ".adtest"', gradle)
        self.assertEqual(gradle.count("applicationIdSuffix"), 3)

    def test_every_id_is_pinned(self):
        """The published id cannot change after the first release, and the
        installed test apps update only while theirs stay."""
        import emulator_smoke
        import measure_install

        store, base = "ir.baazistudio.lastvisit", "ir.gameone.game_app"
        self.assertEqual(
            checker.PACKAGES,
            {"mock": f"{base}.mock", "bazaar": store, "myket": store,
             "adtest": f"{base}.adtest"},
        )
        self.assertEqual(checker.PRIVATE_TEST, f"{base}.mock.privatetest")
        self.assertEqual(emulator_smoke.PACKAGES, checker.PACKAGES)
        # adtest is never measured.
        for flavor in measure_install.FLAVORS:
            self.assertEqual(
                measure_install.package_of(flavor), checker.PACKAGES[flavor]
            )
        # The class keeps the namespace, so a component is <package>/<full name>.
        self.assertEqual(emulator_smoke.ACTIVITY_CLASS, f"{base}.MainActivity")

        gradle = (ROOT / "app/android/app/build.gradle.kts").read_text()
        self.assertIn(f'namespace = "{base}"', gradle)
        default = re.search(r"defaultConfig \{(.*?)\n    \}", gradle, re.S)[1]
        self.assertIn(f'applicationId = "{base}"', default)
        for flavor, ids in (("mock", []), ("bazaar", [store]), ("myket", [store]),
                            ("adtest", [])):
            block = re.search(rf'create\("{flavor}"\) \{{(.*?)\n        \}}', gradle, re.S)
            self.assertEqual(
                re.findall(r'applicationId = "(.*)"', block[1]), ids, flavor
            )
        suffixes = re.findall(r'applicationIdSuffix = "(.*)"', gradle)
        self.assertEqual(suffixes, [".mock", ".mock.privatetest", ".adtest"])

        page = (ROOT / ".github/workflows/page-16k.yml").read_text()
        self.assertIn("FLAVOR: bazaar", page)
        self.assertIn(f"dumpsys package {store} ", page)
        for script in (ROOT / "tool").glob("*.py"):
            if not script.name.startswith("test_"):
                self.assertNotRegex(
                    script.read_text(encoding="utf-8"),
                    rf"{re.escape(base)}[\"'/]\.MainActivity",
                    script.name,
                )


if __name__ == "__main__":
    unittest.main()
