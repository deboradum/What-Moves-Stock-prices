# Table 2 · original

## Published target

| sample | lags | lagged | current | led |
| --- | --- | --- | --- | --- |
| 1926–1985 | 1 | 0.005 | 0.139 | 0.292 |
| 1926–1985 | 3 | 0.01 | 0.192 | 0.333 |
| 1926–1985 | 6 | 0.018 | 0.208 | 0.343 |
| 1926–1985 | 12 | 0.034 | 0.25 | 0.36 |
| 1926–1985 | 24 | 0.035 | 0.289 | 0.393 |
| 1946–1985 | 1 | 0.06 | 0.194 | 0.318 |
| 1946–1985 | 3 | 0.087 | 0.254 | 0.332 |
| 1946–1985 | 6 | 0.08 | 0.259 | 0.327 |
| 1946–1985 | 12 | 0.065 | 0.267 | 0.327 |
| 1946–1985 | 24 | 0.136 | 0.355 | 0.396 |
| 1871–1986 annual | 1 | 0.079 | 0.211 | 0.531 |
| 1871–1986 annual | 2 | 0.117 | 0.15 | 0.521 |
| 1871–1986 annual | 3 | 0.108 | 0.163 | 0.516 |
| 1871–1986 annual | 5 | 0.123 | 0.107 | 0.541 |


## Reproduction

| sample | lags | start | end | n | lagged | current | led |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1926–1985 | 1 | 1928-02 | 1985-10 | 693 | 0.009 | 0.131 | 0.295 |
| 1926–1985 | 3 | 1928-04 | 1985-10 | 691 | 0.015 | 0.145 | 0.313 |
| 1926–1985 | 6 | 1928-07 | 1985-10 | 688 | 0.031 | 0.155 | 0.32 |
| 1926–1985 | 12 | 1929-01 | 1985-10 | 682 | 0.053 | 0.18 | 0.329 |
| 1926–1985 | 24 | 1930-01 | 1985-10 | 670 | 0.071 | 0.204 | 0.363 |
| 1946–1985 | 1 | 1946-01 | 1985-10 | 478 | 0.063 | 0.188 | 0.327 |
| 1946–1985 | 3 | 1946-01 | 1985-10 | 478 | 0.088 | 0.213 | 0.33 |
| 1946–1985 | 6 | 1946-01 | 1985-10 | 478 | 0.091 | 0.218 | 0.336 |
| 1946–1985 | 12 | 1946-01 | 1985-10 | 478 | 0.114 | 0.244 | 0.327 |
| 1946–1985 | 24 | 1946-01 | 1985-10 | 478 | 0.11 | 0.257 | 0.316 |


## Comparisons and notes

Adjusted R². Within each lag count, all three columns use identical dates. The last two return months are lost to leads. The columns successively add the current seven levels and two monthly leads. We include an intercept. Additional deterministic controls are unspecified in Table 2. Its footnote says six series while the surrounding text says seven; we use seven. Future realizations allow feedback from equity prices and cannot be used to forecast these returns.

Adjusted R² in percent. Δ is reproduction minus paper in percentage points.

## 1926–1985

### lagged

| Lags | Paper (%) | Reproduced (%) | Δ (pp) |
| --- | --- | --- | --- |
| 1 | 0.5 | 0.88 | 0.38 |
| 3 | 1.0 | 1.47 | 0.47 |
| 6 | 1.8 | 3.13 | 1.33 |
| 12 | 3.4 | 5.28 | 1.88 |
| 24 | 3.5 | 7.1 | 3.6 |

### current

| Lags | Paper (%) | Reproduced (%) | Δ (pp) |
| --- | --- | --- | --- |
| 1 | 13.9 | 13.11 | -0.79 |
| 3 | 19.2 | 14.5 | -4.7 |
| 6 | 20.8 | 15.53 | -5.27 |
| 12 | 25.0 | 17.99 | -7.01 |
| 24 | 28.9 | 20.36 | -8.54 |

### led

| Lags | Paper (%) | Reproduced (%) | Δ (pp) |
| --- | --- | --- | --- |
| 1 | 29.2 | 29.54 | 0.34 |
| 3 | 33.3 | 31.32 | -1.98 |
| 6 | 34.3 | 32.04 | -2.26 |
| 12 | 36.0 | 32.93 | -3.07 |
| 24 | 39.3 | 36.29 | -3.01 |

## 1946–1985

### lagged

| Lags | Paper (%) | Reproduced (%) | Δ (pp) |
| --- | --- | --- | --- |
| 1 | 6.0 | 6.35 | 0.35 |
| 3 | 8.7 | 8.82 | 0.12 |
| 6 | 8.0 | 9.12 | 1.12 |
| 12 | 6.5 | 11.43 | 4.93 |
| 24 | 13.6 | 10.99 | -2.61 |

### current

| Lags | Paper (%) | Reproduced (%) | Δ (pp) |
| --- | --- | --- | --- |
| 1 | 19.4 | 18.85 | -0.55 |
| 3 | 25.4 | 21.29 | -4.11 |
| 6 | 25.9 | 21.78 | -4.12 |
| 12 | 26.7 | 24.43 | -2.27 |
| 24 | 35.5 | 25.66 | -9.84 |

### led

| Lags | Paper (%) | Reproduced (%) | Δ (pp) |
| --- | --- | --- | --- |
| 1 | 31.8 | 32.69 | 0.89 |
| 3 | 33.2 | 33.02 | -0.18 |
| 6 | 32.7 | 33.57 | 0.87 |
| 12 | 32.7 | 32.65 | -0.05 |
| 24 | 39.6 | 31.62 | -7.98 |
Public-data approximation, 18 November 2026 vintage. Monthly real returns use the Kenneth French market total return and simple CPI deflation. Monthly payouts are implied by the Hi30 portfolio’s total and ex-dividend returns, scaled by its prior ex-dividend index and deflated by CPI. These universes differ from each other and the paper’s NYSE portfolio. Volatility uses the log mean squared daily S&P price change (fractional returns). Schwert includes historical Saturday sessions through the 1962 splice. October 2025 CPI is interpolated and flagged. M1 retains its May 2020 definition break. See DATA_SOURCES.md and METHODS.md for the macro splices, vintage and units. All fits use revised data and measure retrospective association.

Annual panel unavailable. The 1871–1986 specification uses January-to-January Cowles/S&P returns, annual payouts, historical output (GNP in the text, NNP in the table note), real M1, long yields, six-month commercial paper, NNP deflator inflation and summed squared monthly returns. The matching annual panel is absent. Aggregating the monthly proxies would change the experiment.
