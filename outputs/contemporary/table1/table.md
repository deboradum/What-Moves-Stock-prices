# Table 1 · contemporary

| sample | lags | start | end | n | adj_r2 | dividends | production | money | long_rate | short_rate | inflation | volatility |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Contemporary | 3 | 1976-10 | 2026-09 | 600 | 0.17 | 0.027 (0.013) | -0.248 (0.207) | 0.058 (0.048) | -3.613 (0.901) | 0.398 (0.524) | -0.848 (0.721) | -0.026 (0.003) |
| Contemporary | 6 | 1976-10 | 2026-09 | 600 | 0.168 | 0.030 (0.014) | -0.318 (0.212) | 0.070 (0.051) | -3.815 (0.921) | 0.598 (0.549) | -0.881 (0.744) | -0.026 (0.003) |
| Contemporary | 12 | 1976-10 | 2026-09 | 600 | 0.167 | 0.036 (0.015) | -0.293 (0.226) | 0.077 (0.055) | -3.855 (0.968) | 0.247 (0.596) | -1.379 (0.812) | -0.027 (0.003) |
| Contemporary | 24 | 1976-10 | 2026-09 | 600 | 0.143 | 0.035 (0.017) | -0.404 (0.244) | 0.119 (0.060) | -3.389 (1.087) | 0.468 (0.699) | -1.513 (0.903) | -0.029 (0.003) |


Coefficient (conventional second-stage OLS standard error). Each window has its own VAR with an intercept, trend and month indicators. Stage two includes an intercept and trend. Available presample lags precede the window. Inflation uses monthly decimals.


Public-data approximation, 18 November 2026 vintage. Monthly real returns use the Kenneth French market total return and simple CPI deflation. Monthly payouts are implied by the combined French size portfolios’ total and ex-dividend returns, scaled by its prior ex-dividend index and deflated by CPI. These universes differ from each other and the paper’s NYSE portfolio. Volatility uses the log mean squared daily S&P price change (fractional returns). Schwert includes historical Saturday sessions through the 1962 splice. October 2025 CPI is interpolated and flagged. M1 retains its May 2020 definition break. See DATA_SOURCES.md and METHODS.md for the macro splices, vintage and units. All fits use revised data and measure retrospective association.

Annual panel unavailable. The 1871–1986 specification uses January-to-January Cowles/S&P returns, annual payouts, historical output (GNP in the text, NNP in the table note), real M1, long yields, six-month commercial paper, NNP deflator inflation and summed squared monthly returns. The matching annual panel is absent. Aggregating the monthly proxies would change the experiment.
