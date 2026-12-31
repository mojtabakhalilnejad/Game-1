#!/usr/bin/env python3
import json
import pathlib
import tempfile
import unittest

import check_access

PUBLIC = check_access.ROOT


class AccessTest(unittest.TestCase):
    """An invented checkout with a free and a second case."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name).resolve()
        for case in ("first", "second"):
            self.write(f"cases/{case}/case.json", json.dumps({"case": {"id": case}}))
        self.write("packages/bundled_cases/pubspec.yaml",
                   "name: bundled_cases\ndependencies:\n"
                   "  case_first:\n    path: ../../cases/first\n"
                   "  case_second:\n    path: ../../cases/second\n"
                   "flutter:\n  assets:\n    - access.json\n")
        self.lock({"second": "rewarded_ad"})
        self.ads()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def lock(self, locked, version=1):
        self.write("packages/bundled_cases/access.json",
                   json.dumps({"access_version": version, "locked": locked}))

    def ads(self, flavors=""):
        self.write(check_access.ADS,
                   f"const Set<String> realAdFlavors = {{{flavors}}};\n")

    def code(self, flavor):
        return check_access.main([flavor, "--root", str(self.root)])

    def test_a_store_flavor_needs_a_real_provider_to_lock(self):
        self.assertEqual(self.code("mock"), 0)
        for flavor in check_access.STORE_FLAVORS:
            self.assertEqual(self.code(flavor), 1)
        self.ads("'bazaar'")
        self.assertEqual(self.code("bazaar"), 0)
        self.assertEqual(self.code("myket"), 1)

    def test_nothing_locked_builds_everywhere(self):
        self.lock({})
        for flavor in check_access.FLAVORS:
            self.assertEqual(self.code(flavor), 0)

    def test_adtest_may_lock_like_the_mock_and_is_no_store(self):
        self.assertIn("adtest", check_access.FLAVORS)
        self.assertNotIn("adtest", check_access.STORE_FLAVORS)
        # setUp locks a case, as the store test above shows.
        self.assertEqual(self.code("adtest"), 0)
        self.ads("'adtest'")
        for flavor in check_access.FLAVORS:
            self.assertEqual(self.code(flavor), 1, flavor)

    def test_the_mock_cannot_count_as_real(self):
        self.ads("'mock'")
        self.assertEqual(self.code("mock"), 1)
        self.ads()

    def test_only_the_mock_choice_uses_the_stand_in(self):
        self.lock({})
        choice = ("import 'stand_in_ad.dart';\n"
                  "const Set<String> realAdFlavors = {};\n"
                  "RewardedAds rewardedAds({bool mock = isMockBuild}) =>\n"
                  "    mock ? const StandInAds() : const NoRewardedAds();\n")
        hook = ("import '../access/stand_in_ad.dart';\n"
                "    if (isMockBuild) StandInAds.navigator = _navigator;\n")
        self.write(check_access.ADS, choice)
        self.write("app/lib/ui/game_app.dart", hook)
        self.write(check_access.STAND_IN, "class StandInAds {}\n")
        self.assertEqual(self.code("bazaar"), 0)
        for name, text in (
                ("app/lib/other.dart", "final a = StandInAds();\n"),
                ("app/lib/other.dart", "import 'access/stand_in_ad.dart';\n"),
                ("app/lib/other.dart", "final a = rewardedAds(mock: true);\n"),
                ("app/lib/other.dart", "final a = FakeRewardedAds();\n"),
                (check_access.ADS, choice + "final a = const StandInAds();\n"),
                (check_access.ADS, choice + "final a = FakeRewardedAds();\n"),
                (check_access.ADS, choice.replace("= isMockBuild", "= true")),
                ("app/lib/ui/game_app.dart",
                 "    StandInAds.navigator = _navigator;\n")):
            path = self.root / name
            before = path.read_text() if path.exists() else None
            self.write(name, text)
            self.assertEqual(self.code("bazaar"), 1, text)
            if before is None:
                path.unlink()
            else:
                self.write(name, before)
            self.assertEqual(self.code("bazaar"), 0)

    def test_a_bad_file_fails_every_flavor(self):
        for locked, version in (({"third": "rewarded_ad"}, 1),
                                ({"second": "purchase"}, 1),
                                ({}, 2), ({}, True), ([], 1)):
            self.lock(locked, version)
            self.assertEqual(self.code("mock"), 1, (locked, version))
        for text in ("{", '{"access_version": 1, "locked": {}, "locked": {}}'):
            self.write("packages/bundled_cases/access.json", text)
            self.assertEqual(self.code("mock"), 1, text)

    def test_the_file_and_its_asset_entry_go_together(self):
        (self.root / "packages/bundled_cases/access.json").unlink()
        self.assertEqual(self.code("mock"), 1)

    def test_case_one_stays_free(self):
        one = check_access.private_cases.case_id(PUBLIC / "scenarios/nilan-folio")
        self.write("cases/first/case.json", json.dumps({"case": {"id": one}}))
        self.lock({one: "rewarded_ad"})
        self.assertEqual(self.code("mock"), 1)


class PublicBuildTest(unittest.TestCase):
    def test_this_repository_locks_nothing(self):
        for flavor in check_access.FLAVORS:
            self.assertEqual(check_access.check(flavor, PUBLIC), [])


if __name__ == "__main__":
    unittest.main()
