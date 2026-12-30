"""A rubric may not change under a case version that players already have."""
import hashlib
import json
import unittest
from pathlib import Path

SCENARIOS = Path(__file__).resolve().parents[3] / "scenarios"

# (case id, case version) -> (scoring version, SHA-256 of the scoring block).
# Add an entry for a new version; never edit or remove one.
RUBRICS = {
    ("nilan_folio", "0.5.0"): (1, "851285573b887601505ff4128e18f1b2c91af55897763466665d51856f35ce17"),
    ("nilan_folio", "0.6.0"): (2, "f29e1547e72f9004f3258777f34a6062b1358c66a251443074e103b607586e4f"),
}


def digest(block):
    text = json.dumps(block, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class RubricVersionTest(unittest.TestCase):
    def test_every_bundled_rubric_is_recorded(self):
        for path in sorted(SCENARIOS.glob("*/case.json")):
            case = json.loads(path.read_text(encoding="utf-8"))
            if "scoring" not in case:
                continue
            key = (case["case"]["id"], case["case"]["version"])
            found = (case["scoring"]["version"], digest(case["scoring"]))
            with self.subTest(key):
                self.assertEqual(
                    RUBRICS.get(key), found,
                    f"the scoring of {key} is not the recorded one. A changed rubric needs "
                    "a higher scoring.version and a new case.version (old saves would be "
                    "scored with the new weights otherwise), then a new entry in RUBRICS: "
                    f"{key}: {found}")

    def test_a_different_rubric_has_a_higher_version(self):
        latest = {}
        for (case, version), found in sorted(
                RUBRICS.items(),
                key=lambda item: (item[0][0], [int(n) for n in item[0][1].split(".")])):
            before = latest.get(case, found)
            if found != before:
                self.assertGreater(found[0], before[0], (case, version))
            latest[case] = found


if __name__ == "__main__":
    unittest.main()
