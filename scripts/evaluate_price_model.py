"""Out-of-sample evaluation of the production price path (backend/ml/price_prediction_pipeline.py). Prints METRICS ONLY, never rows.

    python scripts/evaluate_price_model.py            # from the project root; about 15 seconds

The original hold-out split measures accuracy on property groups that also appear in training (every group has many rows), so it cannot say
how the model behaves on a group or an area it has not seen. This script evaluates the REAL decision path of ``predict_property_price`` (ML model
only for an (area, block, type) combination seen in training, otherwise the hierarchical-mean fallback) under five protocols: random folds, unseen
full combinations, unseen (area, block, type) groups, unseen areas and unseen blocks. ``routing_matches_production`` proves the vectorised routing
used here is identical to ``predict_property_price`` on a sample, so the numbers describe the shipped behaviour."""
from __future__ import annotations

import inspect
import logging
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold, KFold

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import backend.ml.price_prediction_pipeline as P  # noqa: E402

DATA_DIR = ROOT / "backend" / "datasets"


def load():
    warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
    data = P.load_and_consolidate(str(DATA_DIR)).dropna(subset=["price"]).reset_index(drop=True)
    optional = [c for c in P.OPTIONAL_NUMERIC + ["rooms"] if c in data.columns and data[c].notna().any()]
    return data, P.CATEGORICAL + ["block_number"] + optional, optional


def build_bundle(train, feature_cols, optional):
    cats = {c: sorted(train[c].dropna().unique().tolist()) for c in P.CATEGORICAL}
    name, model = P._make_regressor()
    model.fit(P._build_X(train, feature_cols, cats), np.log1p(train["price"]))
    return P.ModelBundle(model=model, model_name=name, feature_cols=feature_cols, categories=cats, known_blocks=set(train["block_number"].dropna().astype(int)),
                         metrics={}, fallback=P.HierarchicalEstimator().fit(train), optional_features=optional)


def route(b, test):
    """Replica of predict_property_price's path selection: (price, source, low, high, ml_only, fallback_only) per row."""
    ml = np.expm1(b.model.predict(P._build_X(test, b.feature_cols, b.categories)))
    out = []
    for i, r in enumerate(test.itertuples()):
        area, ptype, blk = P._norm_text(r.area_name), P._norm_text(r.property_type), int(r.block_number)
        seen = area in b.categories["area_name"] and ptype in b.categories["property_type"] and blk in b.known_blocks and (area, blk, ptype) in b.fallback.l1
        est = b.fallback.estimate(area, ptype, blk, None)
        price, src = (float(ml[i]), "ml_model") if seen else (est["price"], f"fallback_L{est['level']}")
        std = est["std"]
        out.append((price, src, max(price - std, 0) if std else np.nan, price + std if std else np.nan, float(ml[i]), est["price"]))
    return pd.DataFrame(out, columns=["price", "src", "low", "high", "ml_only", "fallback_only"])


def routing_matches_production(n: int = 250, seed: int = 1):
    """How many of ``n`` sampled rows get the identical price and source from route() and from predict_property_price(). Returns (identical, n)."""
    data, feature_cols, optional = load()
    full = build_bundle(data, feature_cols, optional)
    sample = data.sample(n, random_state=seed)
    mine = route(full, sample)
    same = 0
    for (_, row), (_, rr) in zip(sample.iterrows(), mine.iterrows()):
        res = P.predict_property_price(full, area_name=row.area_name, property_type=row.property_type, block_number=int(row.block_number), rooms=row.rooms)
        same += int(abs(res["predicted_price"] - round(rr["price"], -3)) <= 1 and res["prediction_source"] == rr["src"].replace("_L", "_level_"))
    return same, n


def metrics(y, p):
    y, p = np.asarray(y, float), np.asarray(p, float)
    return {"R2": 1 - ((y - p) ** 2).sum() / ((y - y.mean()) ** 2).sum(), "MAE_M": np.abs(y - p).mean() / 1e6,
            "RMSE_M": np.sqrt(((y - p) ** 2).mean()) / 1e6, "MAPE_pct": 100 * np.mean(np.abs(y - p) / y)}


def run(data, feature_cols, optional, splits):
    parts = []
    for tr_i, te_i in splits:
        tr, te = data.iloc[tr_i], data.iloc[te_i]
        r = route(build_bundle(tr, feature_cols, optional), te)
        r["y"] = te["price"].to_numpy()
        r["type_mean"] = te["property_type"].map(tr.groupby("property_type")["price"].mean()).fillna(tr["price"].mean()).to_numpy()
        r["global_mean"] = tr["price"].mean()
        parts.append(r)
    R = pd.concat(parts, ignore_index=True)
    cols = {"production path": R["price"], "raw ML model on every row": R["ml_only"], "hierarchical-mean fallback only": R["fallback_only"],
            "property-type mean": R["type_mean"], "global mean": R["global_mean"]}
    has = R["low"].notna()
    return {"rows": len(R), "routing": R["src"].value_counts(normalize=True).to_dict(), "metrics": {k: metrics(R["y"], v) for k, v in cols.items()},
            "range_coverage": float(((R["y"] >= R["low"]) & (R["y"] <= R["high"]))[has].mean()), "range_share": float(has.mean())}


def evaluate():
    data, feature_cols, optional = load()
    feat4 = ["area_name", "property_type", "block_number", "rooms"]
    combo = data[feat4].astype(str).agg("|".join, axis=1)
    l1 = data[["area_name", "block_number", "property_type"]].astype(str).agg("|".join, axis=1)
    plans = {
        "random 5-fold": list(KFold(5, shuffle=True, random_state=42).split(data)),
        "unseen full combinations": list(GroupKFold(5).split(data, groups=combo)),
        "unseen (area, block, type) groups": list(GroupKFold(5).split(data, groups=l1)),
        "unseen areas (leave-one-area-out)": list(GroupKFold(data["area_name"].nunique()).split(data, groups=data["area_name"])),
        "unseen blocks (leave-one-block-out)": list(GroupKFold(data["block_number"].nunique()).split(data, groups=data["block_number"])),
    }
    return {name: run(data, feature_cols, optional, splits) for name, splits in plans.items()}


def main() -> int:
    same, n = routing_matches_production()
    print(f"routing replica vs predict_property_price: {same}/{n} identical")
    for name, res in evaluate().items():
        print(f"\n== {name}: {res['rows']} held-out rows | routing " + ", ".join(f"{k} {100 * v:.1f}%" for k, v in res["routing"].items()))
        for k, m in res["metrics"].items():
            print(f"   {k:34s} R2 {m['R2']:7.4f} | MAE {m['MAE_M']:6.2f}M | RMSE {m['RMSE_M']:6.2f}M | MAPE {m['MAPE_pct']:5.1f}%")
        print(f"   reported +/-1 std range covers the true price for {100 * res['range_coverage']:.1f}% of rows ({100 * res['range_share']:.0f}% of rows have a range)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
