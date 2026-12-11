# Sections 6–7: Trading strategy design and backtest (Member 4)

The text of Sections 6 and 7 is in `project_report.ipynb`. `Member_4.ipynb` reproduces every number, table and figure. Run it with **Run All** from this folder or the repo root. It reads `data/event_panel.csv` and `data/etf_prices.csv`, writes three figures to `figures/` (`figure_6_1_move_timing.png`, `figure_7_1_cumulative_returns.png`, `figure_7_2_calibration_vs_oos.png`) and four CSVs to `results/`. It needs pandas, numpy, statsmodels and matplotlib.

## What was tested

Both strategies trade TLT and the dollar-neutral QQQ–SPY pair. Each trade enters at the CPI release-day open and exits at the same day's close, at a cost of 2 bp per ETF leg. Every coefficient comes from the 24 complete calendar months before the release, so the release being traded is never part of its own estimate. The notebook asserts this and reproduces Member 3's reversal slopes. Thresholds are chosen on 2022–23 and tested on the 33 releases from 2024 to 2026.

* **S1, follow:** if |surprise| ≥ 0.10 pp, take sign(trailing close-to-close β × surprise).
* **S2, fade:** if the opening gap exceeds its trailing forecast by ≥ 1.5 residual SDs, trade against it.

## Headline results for the Executive Summary and Conclusion

* **The CPI move happens before the open.** In 2022–23, S1's direction was right, and its positions would have earned 33 bp per trade close-to-close (Sharpe 1.03). From the open, where a trade can actually be entered, they earned 1 bp (Sharpe 0.04).
* **S1 has no edge out of sample:** 8 trades, −15 bp per trade, Sharpe −0.68, max drawdown −1.5%, permutation p = 0.42.
* **S2 worked through 2023 and then failed.** Portfolio Sharpe was 0.96 in 2022–23 (TLT: 63 bp per trade, 67% hit rate, though only 9 trades with p = 0.24). In 2024–26 it fell to −1.09 (9 trades, 22% hit rate). Large opening moves after 2023 continued rather than reversed.
* **Both rules lose before costs out of sample,** so trading costs are not why they fail.
* **Bond sensitivity did not fade.** TLT's trailing gap slope was larger than its 2022–23 value at 76% of out-of-sample releases. The QQQ–SPY slope reversed sign at 52% of them, so a rule frozen at 2022–23 values does worse on the equity leg.
* **Conclusion:** the evidence fits a market that has adjusted correctly to a change in sensitivity, not a mispricing that can be traded after the open. We do not recommend deploying either rule as specified.
* **Caveats for Section 8:** 33 test releases can only detect edges of roughly 20–30 bp per trade. Daily data cannot see the 8:30–9:30 a.m. window, so the natural extension is pre-market and intraday data. S2's entry at the opening print is an optimistic upper bound.
