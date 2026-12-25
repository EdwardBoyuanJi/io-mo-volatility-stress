# Input and timing contract

The opening observation is at 14:55 China time. Store the latest valid bid and ask from the preceding 15 seconds. Preserve timestamps and genuine missing quotes. Keep calendar rows even when a chain is unusable. Never roll forward an exit mark. Exit dates assign each observation to development, validation and test chronologically.

## Local input files

Use UTF-8 CSV with a header in each private/primary and private/third folder. The latter adds the third expiry to the fitted chain. All dates use ISO YYYY-MM-DD. Generated files and market inputs belong under private/.

| File | Fields and units |
|---|---|
| calendar.csv | date in strictly increasing exchange order |
| indices.csv | date, IO, MO with simultaneous CSI 300 and CSI 1000 levels in points |
| processed/quotes.csv | date, root, strike, expiry, side, forward, spot, bid, ask, rate, quote_time. Side is C or P. Annual continuous rates are decimals. Prices are in points. The timestamp is local. |
| holdings.csv | date, book, root, strike, expiry, side, lots. Signed opening lots, one line per unique leg. Derive positions with model.construct on the same opening chain. |
| risk/positions.csv | date, book, root, strike, expiry, side, lots for one portfolio. The risk generator loads opening mids and vols from the chain. |
| test/daily.csv | Rows from replay assigned by exit day. Preserve the UTF-8 header and the complete test calendar. |
| processed/iv.csv | Input to figures.py. Keep date, root, log_k_f, days, iv in decimals, mid, spread and use_in_fit. |

To prepare a folder, align exchange symbols by root and expiry, validate the two-sided quotes, use 11:00 Shibor simple rates for discounting and compute the parity-implied forward from the overlapping near-spot call-put intervals. See Section 3. The release begins with prepared observations. The broker feed and restricted tick archives are managed locally.

## Audit order

1. Split by exit date before assessing quote eligibility. Reconstruct the opening selection from the chain. Keep the same opening book for both methods even when legs disappear the next day.
2. Accumulate only adjacent complete training pairs. Supply the contemporaneous shock to both methods. Score whole-book errors. Inspect status counts before conditional means.
3. Use the absolute loss gap C minus A. Downside events require one return at or below -0.02. Draw circular calendar blocks including missing dates. Intervals below 20 observations are withheld.
4. Keep the exchange settlement exercise on its own clock. The wider chain, penalty comparisons, strike screens and fallback are exploratory. Unobserved dates remain outside paired statistics.
5. Retain failed grids. The local quadratic fit has no global arbitrage guarantee. Use a new time interval to evaluate changes to the specification.

## Independent benchmarks

The manuscript reports validation reversal, missing entries and exits, depth checks, two event examples, block lengths, daily settlement controls, hedge rounding and selection sensitivity. Aggregate errors are in CNY for ten long IO straddles against ten short MO straddles. Conditional scores measure static mark accuracy, with no likelihood assigned to scenario inputs.
