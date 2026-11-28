"""The out-of-sample price evaluation (scripts/evaluate_price_model.py) must describe the SHIPPED behaviour, and its headline findings are pinned
(qualitatively, with wide margins) so a change to the data or the model cannot silently invalidate docs/PRICE_MODEL_EVALUATION.md."""
import importlib.util
import unittest
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("evaluate_price_model", ROOT / "scripts" / "evaluate_price_model.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)


class PriceEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = ev.evaluate()

    def test_the_evaluation_routing_is_identical_to_predict_property_price(self):
        same, n = ev.routing_matches_production(n=200)
        self.assertEqual((same, n), (200, 200), "the script's routing drifted from the production path")

    def test_dataset_shape_the_evaluation_rests_on(self):
        data, features, _ = ev.load()
        self.assertEqual(features, ["area_name", "property_type", "block_number", "rooms"], "no size feature exists in the data or the model")
        self.assertEqual(data["property_id"].duplicated().sum(), 0)
        self.assertGreater(len(data), 12000)

    def test_random_folds_look_good_and_route_almost_everything_to_the_ml_model(self):
        r = self.results["random 5-fold"]
        self.assertGreater(r["metrics"]["production path"]["R2"], 0.90)
        self.assertGreater(r["routing"].get("ml_model", 0), 0.99)

    def test_unseen_groups_and_blocks_use_the_fallback_and_are_as_accurate_as_the_ml_model(self):
        for name in ("unseen full combinations", "unseen (area, block, type) groups", "unseen blocks (leave-one-block-out)"):
            r = self.results[name]
            self.assertEqual(set(r["routing"]), {"fallback_L2"}, name)
            prod, ml = r["metrics"]["production path"], r["metrics"]["raw ML model on every row"]
            self.assertLess(prod["MAE_M"], ml["MAE_M"] * 1.02, f"{name}: the fallback is not worse than the ML model")
            self.assertGreater(prod["R2"], 0.90, name)

    def test_the_model_does_not_generalise_to_an_unseen_area(self):
        r = self.results["unseen areas (leave-one-area-out)"]
        self.assertEqual(set(r["routing"]), {"fallback_L4"})
        self.assertLess(r["metrics"]["production path"]["R2"], 0.65)
        self.assertGreater(r["metrics"]["production path"]["MAPE_pct"], 25)

    def test_the_reported_range_is_not_a_confidence_interval(self):
        cov = [self.results[n]["range_coverage"] for n in ("random 5-fold", "unseen full combinations", "unseen blocks (leave-one-block-out)")]
        for c in cov:
            self.assertLess(c, 0.68, "a +/-1 std range of a normal error would cover about 68%")
            self.assertGreater(c, 0.40)

    def test_baselines_are_ordered_as_documented(self):
        m = self.results["random 5-fold"]["metrics"]
        self.assertGreater(m["production path"]["R2"], m["property-type mean"]["R2"] + 0.3)
        self.assertGreater(m["property-type mean"]["R2"], m["global mean"]["R2"] + 0.3)


if __name__ == "__main__":
    unittest.main()
