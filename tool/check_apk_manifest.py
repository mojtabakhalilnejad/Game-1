#!/usr/bin/env python3
"""Checks the merged binary manifest of a finished APK.

Usage: check_apk_manifest.py {mock|bazaar|myket|adtest} [--private-test]
       [--commit SHA]
       APK [APK ...]

Fails unless the package id is the flavor's, the app is neither debuggable nor
testOnly, it requests and declares no permission but those listed here (never
billing), and no value names a store's app or SDK outside the listed <queries>
(the flavor marker alone excepted). mock may request and declare only the one
permission androidx adds for its own receivers (so no INTERNET).
The flavor marker must be there once and name the flavor asked for: bazaar and
myket share their package id. The build commit must be there once,
as 40 lowercase hex digits, and be SHA when --commit gives one: a build without
--dart-define=GIT_SHA says "unknown" and fails. Output that cannot be read fails.

bazaar, myket and adtest (no store: a test build) have the ad SDK (ADR 0004).
They must request INTERNET and ACCESS_NETWORK_STATE, and no other permission but
androidx's own (so no AD_ID, location or phone state). Nothing in it may be
exported but MainActivity and androidx's profile receiver behind DUMP; the
SDK's uninstall receiver, deep link activity and crash address must be gone;
TRACK_ADVERTISING_ID must be false; cleartext traffic may not be allowed; and
<queries> may hold only the entries listed here, the one place where it may name
a store.

--private-test, with mock alone, expects the id of a private test build in place
of the mock one. Only tool/private_cases.py passes it; without it that id fails.

Reads the manifest with aapt2 of the pinned build tools under ANDROID_HOME.
"""

import re
import subprocess
import sys

import sign_mock

# applicationId and applicationIdSuffix in app/android/app/build.gradle.kts
# (checked by the test). ID is the code's namespace and the base of the test
# builds' ids; the stores know the app by STORE_ID.
ID = "ir.gameone.game_app"
STORE_ID = "ir.baazistudio.lastvisit"
PACKAGES = {
    "mock": f"{ID}.mock", "bazaar": STORE_ID, "myket": STORE_ID,
    "adtest": f"{ID}.adtest",
}
# The mock APK of a private test build, with --private-test only.
PRIVATE_TEST = f"{ID}.mock.privatetest"
# Added by androidx.core; only this app's own signature can hold it.
ALLOWED = "{}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"
STORES = ("bazaar", "myket", "mservices", "billing")
# The <meta-data> that app/android/app/src/main/AndroidManifest.xml fills with
# the build commit (checked by the test).
COMMIT_KEY = f"{ID}.BUILD_COMMIT"
COMMIT = re.compile(r"[0-9a-f]{40}")
# The <meta-data> that the same manifest fills with the name of the Gradle flavor.
FLAVOR_KEY = f"{ID}.STORE_FLAVOR"

# For the flavors with the ad SDK only.
AD_SDK = ("bazaar", "myket", "adtest")
NETWORK = ("android.permission.INTERNET", "android.permission.ACCESS_NETWORK_STATE")
COMPONENTS = ("activity", "activity-alias", "service", "receiver", "provider")
MAIN_ACTIVITY = f"{ID}.MainActivity"
# Exported by androidx; only the shell and the system hold its permission.
PROFILE_RECEIVER = "androidx.profileinstaller.ProfileInstallReceiver"
DUMP = "android.permission.DUMP"
REMOVED = (
    "com.adivery.sdk.core.UninstallReceiver",
    "com.adivery.sdk.networks.adivery.DeepLinkActivity",
    "com.adivery.sdk.sentry.dsn",
)
TRACK = "com.adivery.sdk.TRACK_ADVERTISING_ID"
# What the SDK's own manifest asks to see, and Flutter's PROCESS_TEXT.
QUERY_PACKAGES = (
    "ir.mservices.market", "com.farsitel.bazaar", "com.android.vending",
    "com.huawei.hwid", "com.huawei.hms", "com.huawei.hwid.tv",
)  # fmt: skip
QUERY_DATA = {
    "android.intent.action.VIEW": (
        ("scheme", "myket"), ("scheme", "bazaar"), ("scheme", "market"),
        ("scheme", "http"), ("scheme", "https"),
    ),  # fmt: skip
    "android.intent.action.PROCESS_TEXT": (("mimeType", "text/plain"),),
}

ANDROID = "http://schemas.android.com/apk/res/android:"
# aapt2 also prints the resource id, which is what Android itself goes by.
NAME, DEBUGGABLE, TEST_ONLY, PROTECTION, VALUE = (
    0x01010003, 0x0101000F, 0x01010272, 0x01010009, 0x01010024,
)  # fmt: skip
EXPORTED, PERMISSION, MIME_TYPE, SCHEME = 0x01010010, 0x01010006, 0x01010026, 0x01010027
CLEARTEXT, NETWORK_CONFIG = 0x010104EC, 0x01010527
IDS = {
    "name": NAME,
    "debuggable": DEBUGGABLE,
    "testOnly": TEST_ONLY,
    "protectionLevel": PROTECTION,
    "value": VALUE,
    "exported": EXPORTED,
    "permission": PERMISSION,
    "mimeType": MIME_TYPE,
    "scheme": SCHEME,
    "usesCleartextTraffic": CLEARTEXT,
    "networkSecurityConfig": NETWORK_CONFIG,
}


def android(name):
    """The key of an android: attribute. No name aapt2 prints can contain '='."""
    return f"={name}"
NAMESPACE = re.compile(r" *N: \S+=\S+( \(line=\d+\))?")
ELEMENT = re.compile(r"( *)E: ([\w.-]+) \(line=\d+\)")
ATTRIBUTE = re.compile(r" *A: ([^=(]*)(?:\((0x[0-9a-f]{8})\))?=(.*)")
STRING = re.compile(r'"(.*)" \(Raw: ".*"\)')


def parse(text):
    """The elements of `aapt2 dump xmltree`, as (name, attributes). The
    attributes of IDS are under android(name), every other one under the name
    as printed. Raises ValueError on a line that is not understood, or on an
    attribute that would replace another."""
    elements = []
    for line in text.splitlines():
        if element := ELEMENT.fullmatch(line):
            if not elements and element[2] != "manifest":
                raise ValueError("the root element is not <manifest>")
            elements.append((element[2], {}))
        elif attribute := ATTRIBUTE.fullmatch(line):
            if not elements:
                raise ValueError(f"an attribute outside an element: {line!r}")
            name, number, value = attribute.groups()
            known = next(
                (k for k, v in IDS.items() if number and v == int(number, 16)), None
            )
            if known:
                name = android(known)
            elif name.startswith(ANDROID) and name.removeprefix(ANDROID) in IDS:
                raise ValueError(f"not the resource id of its name: {line!r}")
            if name in elements[-1][1]:
                raise ValueError(f"the same attribute twice: {line!r}")
            string = STRING.fullmatch(value)
            elements[-1][1][name] = string[1] if string else value
        elif not NAMESPACE.fullmatch(line):
            raise ValueError(f"unexpected line: {line!r}")
    names = [name for name, _ in elements]
    if names.count("manifest") != 1 or names.count("application") != 1:
        raise ValueError("not one <manifest> with one <application>")
    return elements


def parents(text):
    """For each element of parse(text), the index of its parent, or None."""
    found, open_elements = [], []
    for line in text.splitlines():
        if element := ELEMENT.fullmatch(line):
            while open_elements and open_elements[-1][0] >= len(element[1]):
                open_elements.pop()
            found.append(open_elements[-1][1] if open_elements else None)
            open_elements.append((len(element[1]), len(found) - 1))
    return found


def queried(elements, above):
    """(problems, indices of the good entries) of everything in <queries>."""
    problems, good = [], set()
    for index, (element, attributes) in enumerate(elements):
        parent = above[index]
        if parent is None or elements[parent][0] != "queries":
            continue
        inside = [i for i, p in enumerate(above) if p == index]
        if element == "package":
            if not inside and attributes == {
                android("name"): attributes.get(android("name"))
            } and attributes[android("name")] in QUERY_PACKAGES:
                good.add(index)
                continue
        elif element == "intent" and not attributes:
            actions = [elements[i][1].get(android("name")) for i in inside
                       if elements[i][0] == "action"]
            data = [elements[i][1] for i in inside if elements[i][0] == "data"]
            if len(inside) == 2 and len(actions) == 1 and len(data) == 1:
                allowed = QUERY_DATA.get(actions[0], ())
                if any(data[0] == {android(key): value} for key, value in allowed):
                    good.update((index, *inside))
                    continue
        said = [elements[i][1] for i in (index, *inside)]
        problems.append(f"<queries> holds what is not listed: <{element}> {said}")
    return problems, good


def ad_sdk_problems(elements, above):
    """The rules of the flavors with the ad SDK, but permissions and <queries>."""
    problems = []
    names = [(e, a.get(android("name"))) for e, a in elements]
    for permission in NETWORK:
        if names.count(("uses-permission", permission)) != 1:
            problems.append(f"does not request {permission} once")
    for index, (element, attributes) in enumerate(elements):
        name = attributes.get(android("name"))
        if name in REMOVED:
            problems.append(f"<{element}> {name} must be removed")
        if attributes.get(android("usesCleartextTraffic"), "false") != "false":
            problems.append(f"<{element}> allows cleartext traffic")
        if android("networkSecurityConfig") in attributes:
            problems.append(f"<{element}> has a network security config")
        if element not in COMPONENTS:
            continue
        said = attributes.get(android("exported"))
        filtered = any(
            elements[i][0] == "intent-filter"
            for i, p in enumerate(above) if p == index
        )
        if not (filtered if said is None else said != "false"):
            continue
        if (element, name) == ("activity", MAIN_ACTIVITY):
            continue
        guarded = attributes.get(android("permission")) == DUMP
        if (element, name) == ("receiver", PROFILE_RECEIVER) and guarded:
            continue
        problems.append(f"exported <{element}> {name}")
    track = [
        attributes.get(android("value"))
        for element, attributes in elements
        if element == "meta-data" and attributes.get(android("name")) == TRACK
    ]
    if track != ["false"]:
        problems.append(f"{TRACK} is {track}, not false once")
    return problems


def problems_in(flavor, text, commit=None, private_test=False):
    """A list of problems; empty means the manifest is correct."""
    try:
        elements = parse(text)
    except ValueError as error:
        return [f"cannot read the manifest: {error}"]
    package = PRIVATE_TEST if private_test else PACKAGES[flavor]
    allowed = ALLOWED.format(package)
    problems, in_queries = [], set()
    if flavor in AD_SDK:
        above = parents(text)
        problems, in_queries = queried(elements, above)
        problems += ad_sdk_problems(elements, above)
    found = elements[0][1].get("package")
    if found != package:
        problems.append(f"package {found}, not {package}")
    for index, (element, attributes) in enumerate(elements):
        for flag in ("debuggable", "testOnly"):
            if attributes.get(android(flag), "false") != "false":
                problems.append(f"<{element}> sets {flag}")
        # Also uses-permission-sdk-23 and any later kind of request.
        if element.startswith("uses-permission"):
            name = attributes.get(android("name"))
            network = flavor in AD_SDK and element == "uses-permission"
            if name != allowed and not (network and name in NETWORK):
                problems.append(f"requests permission {name}")
        if element.startswith("permission"):
            # 0x2 is signature.
            name = attributes.get(android("name"))
            level = attributes.get(android("protectionLevel"), "")
            if name != allowed or level not in ("2", "0x00000002"):
                problems.append(f"declares permission {name}, level {level}")
        marker = element == "meta-data" and attributes.get(android("name")) == FLAVOR_KEY
        for key, value in attributes.items():
            # Only the expected marker's value may name a store.
            if marker and key == android("value") and value == flavor:
                continue
            # Already held to the exact list.
            if index in in_queries:
                continue
            if any(store in value.lower() for store in STORES):
                problems.append(f"<{element}> names a store or billing: {value}")
    return (
        problems
        + flavor_problems(elements, flavor)
        + commit_problems(elements, commit)
    )


def flavor_problems(elements, flavor):
    found = [
        attributes.get(android("value"), "")
        for element, attributes in elements
        if element == "meta-data" and attributes.get(android("name")) == FLAVOR_KEY
    ]
    if len(found) != 1:
        return [f"{len(found)} <meta-data> entries named {FLAVOR_KEY}, not one"]
    if found[0] != flavor:
        return [f"built as flavor {found[0]!r}, not {flavor!r}"]
    return []


def commit_problems(elements, commit):
    found = [
        attributes.get(android("value"), "")
        for element, attributes in elements
        if element == "meta-data" and attributes.get(android("name")) == COMMIT_KEY
    ]
    if len(found) != 1:
        return [f"{len(found)} <meta-data> entries named {COMMIT_KEY}, not one"]
    if not COMMIT.fullmatch(found[0]):
        return [f"the build commit is not 40 lowercase hex digits: {found[0]!r}"]
    if commit is not None and found[0] != commit:
        return [f"built from commit {found[0]}, not {commit}"]
    return []


def check(flavor, path, commit=None, private_test=False):
    said = sign_mock.run(
        [sign_mock.build_tool("aapt2"), "dump", "xmltree",
         "--file", "AndroidManifest.xml", str(path)]
    )  # fmt: skip
    return problems_in(flavor, said, commit, private_test)


def main(argv):
    commit, paths = None, argv[1:]
    private_test = paths[:1] == ["--private-test"]
    if private_test:
        paths = paths[1:]
    if paths[:1] == ["--commit"]:
        commit, paths = "".join(paths[1:2]), paths[2:]
    if (
        not paths
        or argv[0] not in PACKAGES
        or (private_test and argv[0] != "mock")
        or (commit is not None and not COMMIT.fullmatch(commit))
    ):
        print(__doc__, file=sys.stderr)
        return 2
    failed = False
    for path in paths:
        print(f"{argv[0]}: {path}")
        try:
            problems = check(argv[0], path, commit, private_test)
        except (sign_mock.Failed, OSError, subprocess.TimeoutExpired) as error:
            problems = [str(error)]
        for problem in problems:
            print(f"  FAIL: {problem}")
            failed = True
        if not problems:
            print("  manifest OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
