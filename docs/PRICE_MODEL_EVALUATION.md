# Price model: out-of-sample evaluation (2026-11-07)

Reproduce with `python scripts/evaluate_price_model.py` (about 15 seconds; prints metrics only, never rows). Guarded by `tests/backend/test_price_evaluation.py`. Everything here is about the project's **demonstration dataset** (16,000 rows, 13,009 with a price) and says nothing about real market prices.

## The data
Five columns only: area (13 values), block (20), property type (4), rooms (4) and price. **There is no size, bedroom or bathroom column**, so the model cannot use size (the pipeline says so: it ignores such inputs with a warning). Property IDs are unique and there are no duplicate rows. Only 1,037 distinct feature combinations exist, with a median of 12 rows each; price varies within a combination (median coefficient of variation 11.6%). The combination explains 93.3% of price variance in-sample, so the data is close to a lookup table.

## What the original number measures
The stored hold-out metrics (R² 0.9240, MAE 8.86M PKR, RMSE 12.78M, MAPE 18.6%) reproduce exactly on a stratified 80/20 split. But 2,599 of the 2,602 test rows share their exact feature combination with training rows, so that split measures accuracy on **known groups**. It cannot show behaviour on a group or area the model has not seen.

## How production decides (verified)
`predict_property_price` uses the ML model only when the (area, block, type) combination was seen in training; otherwise a hierarchical-mean fallback (L2 area+type, L3 area factor, L4 global type mean) answers, with a confidence label (`high`/`medium`/`low`/`very_low`) and a warning for unknown areas. The evaluation replicates this routing and was checked identical to `predict_property_price` on 250 sampled rows.

## Results (13,009 held-out rows in every protocol)
| Protocol | Production path R² | MAE (PKR) | MAPE | Raw ML model R² | Group-mean baseline |
|---|---|---|---|---|---|
| Random 5-fold (ML for 99.8% of rows) | 0.9214 | 8.78M | 18.6% | 0.9213 | L1 fallback 0.9177 |
| Unseen full combinations (fallback L2) | 0.9253 | 8.63M | 19.4% | 0.9209 | = production |
| Unseen (area, block, type) groups (L2) | 0.9254 | 8.63M | 19.3% | 0.9211 | = production |
| Unseen blocks (L2) | 0.9253 | 8.64M | 19.4% | 0.9209 | = production |
| **Unseen areas** (L4, `very_low`) | **0.5059** | **17.04M** | **35.9%** | 0.4968 | = production |
Simple references on the random folds: property-type mean R² 0.5346 (MAPE 34.2%), global mean R² -0.0003.

## Conclusions
1. **Known groups: about 19% typical error.** R² around 0.92 and MAE of roughly PKR 8.6-8.8 million (median price 53.9M).
2. **The ML model adds almost nothing over a lookup.** An area+type average is as accurate on unseen groups (R² 0.925, MAE 8.63M) as the ML model is on seen ones (0.921, MAE 8.76M); block and rooms carry no measurable extra signal. The finer area+block+type mean (L1) is slightly *worse* (0.9177) because it is noisier.
3. **No generalisation to a new area.** For an area absent from the data, error roughly doubles (MAPE 35.9%, R² 0.51). The system already labels this case `very_low` confidence with a warning; that label is accurate.
4. **The reported `price_range` is not a confidence interval.** It is the price plus or minus one standard deviation of similar listings and covers the true price for only about 57% of rows (89% for unseen areas). The app calls it a "typical range"; it must not be presented as a guaranteed interval.
5. **The confidence label `high` for the ML route** means "seen combination with at least 5 records", not "about 19% error" or better.
6. **No leakage found:** no duplicate rows or IDs; the fallback and ML model are fitted on training rows only in every protocol.

## Not measured / decisions for the owner
No real market data, no time dimension (the "future price" is an assumption-based scenario, not forecast skill), no size feature (none in the data), no check against any external valuation. **Decision:** keep the ML model (about 1.5% lower MAE than nothing on known groups is not a gain over the area+type mean) or simplify to hierarchical means (simpler, equally accurate). The prediction interface was not changed.
