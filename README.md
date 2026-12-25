# Conditional stress tests for CSI 300 and CSI 1000 options

[Read the paper](paper/English.pdf) · [Typeset source](paper/English.tex) · [Study design](METHODS.md)

A trader specifies two index returns. How accurately can we revalue the same four opening options one trading session later? This study compares contract-specific fixed IV (A) with a fitted joint response (C). Both methods receive the realized index returns during replay. The outcome is the change in midpoint value of a static portfolio, in CNY.

![IV surfaces fitted from IO and MO quotes](paper/preview.png)

| Intraday comparison | Paired / scheduled | A MAE | C MAE |
| --- | ---: | ---: | ---: |
| Validation | 78 / 211 | 6,909 | 9,056 |
| Test | 87 / 212 | 17,494 | 13,491 |
| Test downside | 16 / 35 | 34,465 | 18,668 |

C wins on 13 of the 16 scored downside sessions. The original stress endpoint has fewer than 20 paired observations, so the study suppresses its bootstrap interval. In the independent settlement analysis, both block intervals include zero. No scored downside date established enough displayed depth for all four ten-lot legs at both ends. See Section 6 and Appendix A for failures and the no-arbitrage sensitivity.

## Run locally

Python 3.11+ with the standard library suffices for pricing and chronological replay. Use the project root as the working directory. Licensed snapshots, credentials and account holdings stay outside version control.

    python3 -B -m unittest -v
    python3 -B replay.py private/primary private/replay.csv
    python3 -B audit.py
    python3 -B diagnostics.py
    python3 -B matrix.py private/monitor private/monitor/risk

The last command expects a local positions.csv and writes an offline matrix.html. Choose two shocks, rotate the IV surfaces, and select a tenor or a strike-to-forward slice. The page values static legs and does not submit orders. Keep custom reports inside private/. The optional chart generator uses Matplotlib and NumPy. The typeset paper ships with its vector figures. Run XeLaTeX twice inside paper/ with Times New Roman available.

## Evidence and scope

Run the numerical tests without data. Replaying the empirical estimates also requires legally obtained quote and index histories in the documented schema. The published English paper contains the aggregate controls and the source for each market input. The local archive retains the original manifests. This repository extracts the numerical routines from that archive, so local source hashes refer to the locked version there. New analyses after opening the test sample are labeled exploratory.

- model.py and calibration.py implement option inversion, fitting and expanding-window calibration.
- replay.py and research.py implement paired repricing, losses and event blocks.
- stress.py and matrix.py provide scenario checks and an offline dashboard.
- audit.py and diagnostics.py examine scale, availability and discrete price constraints.
- figures.py renders the study figures from the local panel.

Data rights remain with the respective providers. Use your own authorized data access.

## Additional event diagnostics

Run python3 regimes.py for the upside, dispersion and deeper decline screens after preparing test/daily.csv. The four aggregate CSV files are released for readers without a data subscription. The original stress subset is defined before the supplementary screens. See Appendix D. For asset licensing, retain local venue archives and vendor history outside the public folder.

The main study uses Shanghai Interbank Offered Rate (Shibor) quotes. The standard 14:55 observation precedes the daily close. The strikes and maturities are chosen before exit marks enter. Position selection and stress-date conditioning are distinct steps. Readers can inspect the empirical formula in model.py and the opening-to-exit order in replay.py.

## Chronological release audit

Run `python3 -B chronology.py private/primary` on the licensed primary panel. The check walks the exchange calendar, independently counts all earlier adjacent fits at every origin, rebuilds the opening holdings, and reproduces the published MAE and RMSE for both methods in each period. For each split it also removes later prices and chains at the first scored exit and compares the full sequence through that exit. This tests future-data dependence in replay. Upstream source revisions and the choice of snapshots require separate review. Use Python with assertions enabled.
