"""Elixirs and Incense were removed on Seasonal realms (Lord of Hatred); potion upgrades since 2.5.0."""
import copy, glob, json, os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skill", "scripts"))
import render_build as R  # noqa: E402


class RemovedConsumablesTest(unittest.TestCase):
    def setUp(self):
        self.guides = {f: json.load(open(f)) for f in glob.glob(os.path.join(ROOT, "guides", "*", "*.json"))}

    def test_no_guide_recommends_removed_consumables(self):
        for f, d in self.guides.items():
            self.assertEqual(R.removed_consumables(d), [], f)

    def test_renderer_refuses_elixir_incense_and_potion_upgrades(self):
        d = copy.deepcopy(next(iter(self.guides.values())))
        for bad in ["Elixir of Advantage for pushing", "Incense with Maximum Life",
                    "Upgrade Healing Potions at the Alchemist", "Potion upgrades as levels unlock"]:
            d.setdefault("systems", {})["consumables"] = [bad]
            self.assertTrue(R.removed_consumables(d), bad)
            errors, _ = R.validate(d)
            self.assertTrue(any("removed consumable" in e for e in errors), bad)

    def test_other_consumables_still_allowed(self):
        d = copy.deepcopy(next(iter(self.guides.values())))
        d.setdefault("systems", {})["consumables"] = ["Healing Potions scale with Maximum Life", "Scroll of Escape"]
        self.assertEqual(R.removed_consumables(d), [])


if __name__ == "__main__":
    unittest.main()
